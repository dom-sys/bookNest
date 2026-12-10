import collections
from datetime import datetime
import json
from decimal import Decimal, ROUND_HALF_UP
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from tkinter import font as tkfont
from .ai import Assistant
from .config import DEMOTE_WARNINGS, VIP_BOOKS, VIP_SPEND_CENTS


class App(tk.Tk):
    def __init__(self, service):
        super().__init__()
        self.svc = service
        self.ai = Assistant(service)
        self.title('BookNest • Your local reading room')
        self.geometry('1180x840')
        self.minsize(900, 640)
        self.cart = []
        self.messages = queue.Queue()
        self.busy = False
        self.displayed_user = None
        self.page = 0
        self.picture = ''
        self._home_scroll_position = 0.0
        self._configure_theme()

        header = ttk.Frame(self, padding=(24, 18, 24, 12))
        header.pack(fill='x')

        brand = ttk.Frame(header)
        brand.pack(side='left')
        ttk.Label(brand, text='BookNest', style='Brand.TLabel').pack(anchor='w')
        ttk.Label(brand, text='A little room for your next adventure',
                  style='Muted.TLabel').pack(anchor='w', pady=(1, 0))
        self.identity = ttk.Label(header, style='Identity.TLabel', padding=(14, 9))
        self.identity.pack(side='right', anchor='center')

        controls = ttk.Frame(self, padding=(24, 0, 24, 8))
        controls.pack(fill='x')
        self.auth_controls = ttk.Frame(controls)
        self.auth_controls.pack(side='left')
        self.auth_buttons = {}
        for key, label, action, button_style in (
            ('join', 'Join BookNest', self.register, 'TButton'),
            ('login', 'Face login', self.login, 'Soft.TButton'),
            ('recovery', 'Admin recovery', self.recovery, 'Quiet.TButton'),
            ('logout', 'Log out', self.logout, 'Soft.TButton'),
        ):
            self.auth_buttons[key] = ttk.Button(
                self.auth_controls, text=label, style=button_style,
                command=self.guard(action),
            )
        ttk.Button(controls, text='A +', width=5, style='Quiet.TButton',
                   command=lambda: self.resize_font(1)).pack(side='right')
        ttk.Button(controls, text='A -', width=5, style='Quiet.TButton',
                   command=lambda: self.resize_font(-1)).pack(side='right', padx=4)
        ttk.Label(controls, text='Text size', style='Muted.TLabel').pack(
            side='right', padx=8)

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True, padx=24, pady=(4, 0))
        self.frames = {}
        for name in ('Home', 'Catalog', 'Cart', 'My Account', 'Assistant', 'SU Console'):
            frame = ttk.Frame(self.tabs, padding=16)
            self.tabs.add(frame, text=name)
            self.frames[name] = frame
        self.status = tk.StringVar(value='Ready • Find something worth getting lost in')
        self.status_label = ttk.Label(self, textvariable=self.status, style='Muted.TLabel',
                                      padding=(24, 8))
        self.status_label.pack(fill='x')
        self._notice_job = None
        # Some fixed tabs
        self.make_catalog()
        self.make_chat()
        self.make_admin()
        self._camera = None
        self._camera_frame = None
        self.svc.face.preview = self.camera_frame
        self.refresh()
        # Timers
        # One wheel handler for the whole app: Home scrolls from anywhere over it.
        for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.bind_all(sequence, self._route_wheel, add='+')
        try:  # Tk 9 reports laptop touchpad two-finger scrolling as a separate event.
            self.bind_all('<TouchpadScroll>', self._route_touchpad, add='+')
        except tk.TclError:
            pass  # Older Tk: touchpads arrive as <MouseWheel>, already handled.
        self.after(100, self.poll)
        self.after(30_000, self.idle_check)
        self.after(300, self.first_run)

    def _configure_theme(self):
        """Shared presentation settings; no business rules live here."""
        self.colors = {
            'background': '#F4F0E6', 'paper': '#FFFCF5', 'ink': '#302F28',
            'muted': '#686A5C', 'green': '#3E5C49', 'hover': '#304A3A',
            'sage': '#E4EBDD', 'line': '#D8DDCE', 'clay': '#986349',
        }
        c = self.colors
        self.configure(background=c['background'])
        families = {name.casefold(): name for name in tkfont.families(self)}
        self._heading_family = next((families[f.casefold()] for f in ('Georgia', 'DejaVu Serif', 'Times')
                                     if f.casefold() in families), tkfont.nametofont('TkDefaultFont').actual('family'))
        body_family = next((families[f.casefold()] for f in ('Segoe UI', 'DejaVu Sans', 'Arial', 'Helvetica')
                            if f.casefold() in families), tkfont.nametofont('TkDefaultFont').actual('family'))
        tkfont.nametofont('TkDefaultFont').configure(family=body_family, size=10)
        tkfont.nametofont('TkTextFont').configure(family=body_family, size=10)
        self._display_fonts = {}
        for name, size in (('brand', 26), ('hero', 25), ('section', 15), ('book', 15)):
            self._display_fonts[name] = tkfont.Font(
                self, family=self._heading_family, size=size, weight='bold')
        self._display_fonts['eyebrow'] = tkfont.Font(self, family=body_family, size=9, weight='bold')
        self._display_fonts['shelf'] = tkfont.Font(self, family=self._heading_family, size=11, weight='bold')
        self._display_fonts['price'] = tkfont.Font(self, family=body_family, size=12, weight='bold')
        self.option_add('*Text.background', c['paper'])
        self.option_add('*Text.foreground', c['ink'])
        self.option_add('*Text.insertBackground', c['green'])
        self.option_add('*Text.selectBackground', c['sage'])
        self.option_add('*Text.selectForeground', c['ink'])
        self.option_add('*Text.highlightThickness', 1)
        self.option_add('*Text.highlightBackground', c['line'])
        self.option_add('*Text.relief', 'flat')
        self.option_add('*Text.padX', 12)
        self.option_add('*Text.padY', 10)
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', background=c['background'], foreground=c['ink'],
                        font='TkDefaultFont')
        for name, bg in (('TFrame', c['background']), ('Paper.TFrame', c['paper']),
                         ('Hero.TFrame', c['sage'])):
            style.configure(name, background=bg)
        style.configure('TLabel', background=c['background'], foreground=c['ink'])
        style.configure('Muted.TLabel', foreground=c['muted'])
        style.configure('Notice.TLabel', background=c['green'], foreground='#FFFFFF')
        style.configure('Brand.TLabel', font=self._display_fonts['brand'],
                        foreground=c['green'])
        style.configure('Identity.TLabel', background=c['sage'], foreground=c['green'])
        style.configure('Hero.TLabel', background=c['sage'], foreground=c['green'],
                        font=self._display_fonts['hero'])
        style.configure('HeroBody.TLabel', background=c['sage'], foreground=c['ink'])
        style.configure('Eyebrow.TLabel', background=c['sage'], foreground=c['green'])
        style.configure('Section.TLabel', font=self._display_fonts['section'])
        style.configure('Book.TLabel', background=c['paper'],
                        font=self._display_fonts['book'])
        style.configure('Paper.TLabel', background=c['paper'])
        style.configure('PaperMuted.TLabel', background=c['paper'], foreground=c['muted'])
        style.configure('Category.TLabel', background=c['paper'], foreground=c['clay'])
        style.configure('Price.TLabel', background=c['paper'], foreground=c['green'],
                        font=('TkDefaultFont', 12, 'bold'))
        style.configure('TLabelframe', background=c['paper'], bordercolor=c['line'])
        style.configure('TLabelframe.Label', background=c['paper'], foreground=c['muted'])
        for name, bg, fg in (
            ('TButton', c['green'], '#FFFFFF'),
            ('Soft.TButton', c['sage'], c['green']),
            ('Quiet.TButton', c['background'], c['green']),
        ):
            style.configure(name, background=bg, foreground=fg, borderwidth=0,
                            padding=(14, 9), focusthickness=2, focuscolor=c['clay'])
            style.map(name, background=[('disabled', '#E2E0D7'),
                      ('pressed', c['hover'] if name == 'TButton' else '#CCD9C4'),
                      ('active', c['hover'] if name == 'TButton' else '#DCE5D3')],
                      foreground=[('disabled', '#77796F')])
        style.configure('TNotebook', background=c['background'], borderwidth=0)
        style.configure('TNotebook.Tab', background=c['background'], padding=(18, 10),
                        borderwidth=0)
        style.map('TNotebook.Tab', background=[('selected', c['green']),
                  ('active', c['sage'])], foreground=[('selected', '#FFFFFF')])
        style.configure('Treeview', background=c['paper'], fieldbackground=c['paper'],
                        foreground=c['ink'], rowheight=36, borderwidth=0)
        style.map('Treeview', background=[('selected', c['green'])],
                  foreground=[('selected', '#FFFFFF')])
        style.configure('Treeview.Heading', background=c['sage'], padding=(8, 10),
                        foreground=c['green'], borderwidth=0)
        style.configure('TEntry', fieldbackground=c['paper'], padding=7,
                        bordercolor=c['line'], insertcolor=c['green'])
        style.configure('TCombobox', padding=6, fieldbackground=c['paper'])
        style.configure('Cozy.Horizontal.TProgressbar', troughcolor=c['sage'], background=c['green'],
                        bordercolor=c['line'], lightcolor=c['green'], darkcolor=c['green'], thickness=8)
        style.configure('Vertical.TScrollbar', background='#CAD4C0',
                        troughcolor=c['background'], borderwidth=0, arrowsize=13)

    def _update_account_controls(self, user):
        for button in self.auth_buttons.values():
            button.pack_forget()
        keys = ('join', 'login', 'recovery') if user is None else ('logout',)
        for key in keys:
            self.auth_buttons[key].pack(side='left', padx=(0, 8))
        role_names = {'VS': 'Visitor', 'RC': 'Registered customer',
                      'VC': 'VIP customer', 'SU': 'Administrator'}
        if user:
            identity = f"{user['name']}  ·  {role_names.get(user['role'], user['role'])}"
            if user['role'] in ('RC', 'VC'):
                identity += f"  ·  {self.svc.dollars(user['balance'])}"
        else:
            identity = 'Visitor  ·  Make yourself at home'
        self.identity.configure(text=identity)

    def _draw_reading_nook(self, canvas):
        """Original vector illustration, drawn locally without external assets."""
        # Window, hills, curtains, and a little wooden shelf.
        canvas.create_rectangle(58, 12, 222, 115, fill='#FCF7DE', outline='#6E8270', width=3)
        canvas.create_oval(172, 24, 197, 49, fill='#EBCF84', outline='')
        canvas.create_polygon(60, 92, 107, 51, 154, 94, 188, 67, 220, 92,
                              220, 113, 60, 113, fill='#B4C6A2', outline='')
        canvas.create_polygon(60, 103, 126, 80, 175, 100, 220, 86,
                              220, 113, 60, 113, fill='#829F7F', outline='')
        canvas.create_line(140, 13, 140, 113, fill='#6E8270', width=3)
        canvas.create_line(60, 62, 220, 62, fill='#6E8270', width=3)
        canvas.create_polygon(46, 9, 73, 9, 63, 92, 44, 111,
                              fill='#F1E8D2', outline='#D0C7AE')
        canvas.create_polygon(208, 9, 235, 9, 237, 111, 218, 92,
                              fill='#F1E8D2', outline='#D0C7AE')
        canvas.create_rectangle(29, 124, 270, 133, fill='#987550', outline='')
        for x, y, w, color in ((65, 96, 13, '#748868'), (80, 87, 15, '#B8795E'),
                                (98, 92, 12, '#D1B875'), (113, 100, 17, '#657B75')):
            canvas.create_rectangle(x, y, x+w, 123, fill=color, outline='')
            canvas.create_line(x+3, y+5, x+w-3, y+5, fill='#EEE6CA')
        # A warm cup and steam.
        canvas.create_oval(158, 103, 182, 121, outline='#A66F4D', width=3)
        canvas.create_rectangle(146, 99, 169, 122, fill='#C18A65', outline='')
        canvas.create_oval(146, 96, 169, 103, fill='#ECD8B6', outline='#C18A65')
        canvas.create_line(153, 91, 149, 84, 155, 76, smooth=True, fill='#8E9A86', width=2)
        # Leafy plant.
        canvas.create_polygon(213, 103, 244, 103, 240, 124, 217, 124,
                              fill='#A66E50', outline='')
        canvas.create_line(229, 105, 229, 59, fill='#4C7155', width=2)
        for x, y in ((213, 80), (228, 70), (213, 61), (229, 51)):
            canvas.create_oval(x, y, x+17, y+10, fill='#638462', outline='')

    def _book_cover(self, parent, book, index):
        """Use the saved cover when readable; otherwise draw an original placeholder."""
        cover = tk.Canvas(parent, width=82, height=116, highlightthickness=0,
                          background=self.colors['paper'])
        self._paint_cover(cover, book, index)
        return cover

    def _paint_cover(self, cover, book, index, x=0, y=0):
        """Draw an 82x116 book cover at (x, y) on a canvas."""
        if not hasattr(cover, '_images'):
            cover._images = []
        if book.get('cover'):
            try:
                from PIL import Image, ImageTk, ImageOps
                with Image.open(self.svc.store.root / book['cover']) as image:
                    image = ImageOps.contain(image.convert('RGB'), (82, 116))
                    photo = ImageTk.PhotoImage(image, master=self)
                cover.create_image(x + 41, y + 58, image=photo)
                cover._images.append(photo)  # Keep a reference or Tk drops the image.
                return
            except (ImportError, OSError, ValueError):
                pass
        colors = ('#526E5A', '#A06B52', '#697C85')
        color = colors[index % len(colors)]
        marker = cover.create_line(0, 0, 0, 0)
        cover.create_rectangle(2, 1, 81, 115, fill=color, outline='')
        cover.create_rectangle(9, 7, 75, 109, outline='#DFD4AF')
        cover.create_line(6, 1, 6, 115, fill='#FFFFFF', stipple='gray50')
        # Small botanical motif and the real title, rather than a fake cover image.
        cover.create_line(42, 81, 42, 60, fill='#E4D9B7', width=2)
        cover.create_oval(30, 64, 42, 72, fill='#E4D9B7', outline='')
        cover.create_oval(42, 58, 54, 66, fill='#E4D9B7', outline='')
        import textwrap
        cover_lines = textwrap.wrap(book['title'], width=11, break_long_words=False)
        if len(cover_lines) > 3:
            cover_lines = cover_lines[:3]
            cover_lines[2] = cover_lines[2][:9].rstrip() + '…'
        # Top-anchored so long titles grow downward instead of off the cover.
        cover.create_text(43, 12, text='\n'.join(cover_lines), anchor='n', justify='center',
                          font=(self._heading_family, 7, 'bold'), fill='#FFF7DF')
        cover.create_text(43, 96, text='BOOKNEST', font=('TkDefaultFont', 6), fill='#E4D9B7')
        self._offset_from(cover, marker, x, y)

# Error Handling | Background Work
# Helps ensurs responsitivity 
    def destroy(self):
        # Cancel scheduled Tcl callbacks before destroying their Python commands.
        for callback in self.tk.call('after', 'info'):
            self.after_cancel(callback)
        super().destroy()

    def guard(self, function):
        def run(*args):
            if self.busy:
                self.status.set('Please wait for the current operation to finish.')
                return
            try:
                return function(*args)
            except Exception as exc:
                messagebox.showerror('BookNest', str(exc), parent=self)
        return run

    def worker(self, task, done=None, refresh=True, status=None):
        """Run task off the Tk thread. refresh=False skips the full UI rebuild
        for read-only work such as chat answers."""
        if self.busy:
            self.status.set('Please wait for the current operation to finish.')
            return
        self.busy = True
        self.status.set(status or 'Working… Camera windows may open separately; ESC cancels capture.')
        def run():
            try:
                result = task()
                self.messages.put(('result', (done, result, refresh)))
            except Exception as exc:
                self.messages.put(('error', (str(exc), refresh)))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, data = self.messages.get_nowait()
                try:
                    self._handle_message(kind, data)
                except Exception as exc: 
                    messagebox.showerror('BookNest', str(exc), parent=self)
        except queue.Empty:
            pass
        finally:
            self.after(100, self.poll)

    def _handle_message(self, kind, data):
        if kind == 'call':
            data()
        elif kind == 'confirm':
            name, distance, event, answer = data
            try:
                answer.append(messagebox.askyesno('Confirm identity', f'Is this you: {name}?\nRecognition distance: {distance:.1f}', parent=self))
            finally:
                event.set()  # release the waiting login thread
        else:
            self.busy = False
            self.status.set('Ready')
            if kind == 'error':
                message, refresh = data
                messagebox.showerror('BookNest', message, parent=self)
            else:
                callback, result, refresh = data
                if callback:
                    callback(result)
            if refresh:
                self.refresh()

# Accesibility feature and activity monitors
    def idle_check(self):
        import time
        from .config import IDLE_SECONDS
        if not self.busy and self.svc.session._user_id and time.monotonic() - self.svc.session.touched > IDLE_SECONDS:
            self.svc.session.logout()
            self.cart.clear()
            self.refresh()
            self.status.set('Logged out after 15 minutes of inactivity.')
        self.after(30_000, self.idle_check)

    def resize_font(self, delta):
        font = tkfont.nametofont('TkDefaultFont')
        old_size = font.cget('size')
        new_size = max(9, min(20, old_size + delta))
        applied = new_size - old_size
        font.configure(size=new_size)
        tkfont.nametofont('TkTextFont').configure(size=new_size)
        for display_font in self._display_fonts.values():
            display_font.configure(size=display_font.cget('size') + applied)
        ttk.Style(self).configure('Treeview', rowheight=max(36, new_size * 2 + 12))
        # Canvas text does not re-flow by itself: redraw Home at the new size.
        if hasattr(self, 'home_canvas'):
            self._home_signature = None
            if self._current_tab() == 'Home':
                self.render_home()
            else:
                self._stale.add('Home')

    def first_run(self):
        if not any(u['role'] == 'SU' for u in self.svc.store.snapshot()['users']):
            secret = simpledialog.askstring('First-run setup', 'Create the administrator recovery passphrase (12+ characters).\nStore it safely; it is never displayed again.', show='*', parent=self)
            if secret:
                try:
                    self.svc.setup_admin(secret)
                    messagebox.showinfo('BookNest', 'Administrator created. Use Admin recovery to log in and enroll a face.', parent=self)
                except ValueError as exc:
                    messagebox.showerror('BookNest', str(exc), parent=self)
                    self.after(200, self.first_run)

    def camera_frame(self, frame, title):
        """Called by FaceIdentity on the camera thread for every frame (None = finished)."""
        if frame is None:
            self.messages.put(('call', self.close_camera))
            return
        if self._camera is None and self._camera_frame is None:
            self.messages.put(('call', lambda: self.open_camera(title)))
        self._camera_frame = frame 

    def open_camera(self, title):
        if self._camera is not None:
            return
        window = tk.Toplevel(self)
        window.title(title)
        window.transient(self)
        window.resizable(False, False)
        ttk.Label(window, text='Move gently left/right and look up/down until it finishes.',
                  padding=(12, 10, 12, 4)).pack(anchor='w')
        picture = ttk.Label(window)
        picture.pack(padx=12)
        ttk.Button(window, text='Cancel', command=self.svc.face.cancel.set).pack(pady=10)
        window.protocol('WM_DELETE_WINDOW', self.svc.face.cancel.set)
        self._camera = (window, picture)
        self.show_camera_frame()

    def show_camera_frame(self):
        if self._camera is None:
            return
        window, picture = self._camera
        if not window.winfo_exists():  # closed elsewhere i.e refreshing the page
            self._camera = None
            return
        frame = self._camera_frame
        if frame is not None:
            from PIL import Image, ImageTk
            image = Image.fromarray(frame)
            image.thumbnail((640, 480))
            photo = ImageTk.PhotoImage(image, master=window)
            picture.configure(image=photo)
            picture.image = photo  # keep a reference or Tk shows absolutely f nothing
        window.after(40, self.show_camera_frame)

    def close_camera(self):
        if self._camera is not None and self._camera[0].winfo_exists():
            self._camera[0].destroy()
        self._camera = None
        self._camera_frame = None
    

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

# Authentication aspects - facial rec login 
    def register(self):
        values = self.form('Join BookNest', [('username', 'Username', ''), ('name', 'Display name', ''), ('deposit', 'Opening deposit ($)', '25.00')])
        if values:
            messagebox.showinfo('Face enrollment', 'Your face images will be stored only on this computer.\nMove gently left/right and look up/down during capture.\nContinue only if you consent. Cancel in the camera window to stop.', parent=self)
            self.worker(lambda: self.svc.register(values['username'], values['name'], values['deposit']))

    def login(self):
        def confirm(name, distance):
            event, answer = threading.Event(), []
            self.messages.put(
                ('confirm', (name, distance, event, answer))
            )
            event.wait()
            return answer[0]

        self.worker(lambda: self.svc.login_face(confirm))

    def recovery(self):
        secret = simpledialog.askstring('Administrator recovery', 'Recovery passphrase:', show='*', parent=self)
        if secret:
            self.worker(lambda: self.svc.recover_admin(secret))

    def logout(self):
        self.svc.session.logout()
        self.cart.clear()
        self.refresh()

#refresh to sync the whole UI with the current state or else crash
    def refresh(self):
        user = self.svc.me()
        uid = user['id'] if user else None
        if self.displayed_user != uid:
            self.cart.clear()
            self.chat_output.configure(state='normal')
            self.chat_output.delete('1.0', 'end')
            self.chat_output.configure(state='disabled')
            self.ollama_status = None
            for child in self.winfo_children():
                if isinstance(child, tk.Toplevel):
                    child.destroy()
            self.displayed_user = uid
        self._update_account_controls(user)
        self.tabs.tab(self.frames['Cart'], text=f'Cart ({len(self.cart)})' if self.cart else 'Cart')
        self.tabs.tab(self.frames['SU Console'], state='normal' if user and user['role'] == 'SU' else 'hidden')
        # Catalog stays current because SU Console actions use its selection.
        self.search()
        # Other tabs are rebuilt only when visible; the rest wait until opened.
        self._stale = {'Home', 'Cart', 'My Account'}
        self._render_current_tab()

    def _current_tab(self):
        # Match by frame, not label text: the Cart label carries a live count.
        selected = self.tabs.select()
        return next((name for name, frame in self.frames.items() if str(frame) == selected), None)

    def _render_current_tab(self):
        name = self._current_tab()
        if name in getattr(self, '_stale', set()):
            self._stale.discard(name)
            {'Home': self.render_home, 'Cart': self.render_cart,
             'My Account': self.render_account}[name]()

# The following are for tabs, their content, and interaction with the service layer
# Home tab: everything is drawn on ONE canvas. Canvas shapes are far cheaper for
# Tk to show than ~150 separate widgets, so switching to Home stays quick.
# render_home() builds a plain data model; the canvas is redrawn only when the
# model (or the window width) changes.
    def make_home(self):
        frame = self.frames['Home']
        canvas = tk.Canvas(frame, background=self.colors['background'],
                           highlightthickness=0, yscrollincrement=20, takefocus=1)
        scrollbar = ttk.Scrollbar(frame, orient='vertical', command=canvas.yview)
        # Tk on Windows scrolls a canvas by shifting the old pixels and repainting only
        # the newly exposed strip; with display scaling that leaves ghost fragments.
        # After the view moves, repaint the whole visible area once.
        self._home_view = None
        self._home_repaint_job = None
        def on_scroll(first, last):
            scrollbar.set(first, last)
            if (first, last) == self._home_view:
                return
            self._home_view = (first, last)
            if self._home_repaint_job is None:
                self._home_repaint_job = self.after_idle(self._home_repaint)
        canvas.configure(yscrollcommand=on_scroll)
        scrollbar.pack(side='right', fill='y', padx=(10, 0))
        canvas.pack(side='left', fill='both', expand=True)
        self.home_canvas = canvas
        self._home_model = None
        self._home_signature = None
        self._home_width = 0
        self._home_redraw_job = None
        self._home_buttons = []
        self._home_focus = None
        canvas.bind('<Configure>', self._home_resized)
        for key, amount, unit in (('<Down>', 1, 'units'), ('<Up>', -1, 'units'),
                                  ('<Next>', 1, 'pages'), ('<Prior>', -1, 'pages')):
            canvas.bind(key, lambda event, a=amount, u=unit: canvas.yview_scroll(a, u))
        canvas.bind('<Home>', lambda event: canvas.yview_moveto(0))
        canvas.bind('<End>', lambda event: canvas.yview_moveto(1))
        canvas.bind('<Button-1>', lambda event: canvas.focus_set())
        canvas.bind('<Tab>', lambda event: self._home_move_focus(1))
        canvas.bind('<Shift-Tab>', lambda event: self._home_move_focus(-1))
        canvas.bind('<Return>', lambda event: self._home_activate())
        canvas.bind('<space>', lambda event: self._home_activate())

    def _home_repaint(self):
        """Force a full repaint: re-applying any canvas option invalidates the whole window."""
        self._home_repaint_job = None
        if self.home_canvas.winfo_exists():
            self.home_canvas.configure(background=self.colors['background'])

    def _home_resized(self, event):
        if abs(event.width - self._home_width) <= 4:
            return
        self._home_width = event.width
        if self._home_redraw_job:
            self.after_cancel(self._home_redraw_job)
        def redraw():
            self._home_redraw_job = None
            if self._home_model is not None:
                self._draw_home(self._home_model)
        self._home_redraw_job = self.after(60, redraw)  # Debounce live window resizing.

    # Small drawing helpers -------------------------------------------------
    def _offset_from(self, canvas, marker, x, y):
        """Move every item drawn after `marker` by (x, y), then drop the marker."""
        for item in canvas.find_all():
            if item > marker:
                canvas.move(item, x, y)
        canvas.delete(marker)

    def _hc_text(self, x, y, text, font=None, fill=None, width=None, anchor='nw', justify='left'):
        """Draw text; return its bottom y."""
        c = self.home_canvas
        item = c.create_text(x, y, text=text, anchor=anchor, justify=justify,
                             font=font or tkfont.nametofont('TkDefaultFont'),
                             fill=fill or self.colors['ink'], width=width)
        return c.bbox(item)[3]

    def _hc_rounded(self, x0, y0, x1, y1, r=8, **options):
        points = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                  x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return self.home_canvas.create_polygon(points, smooth=True, **options)

    def _hc_card(self, x0, y0, x1, y1, fill=None):
        """Card background drawn behind content already placed in that area."""
        item = self._hc_rounded(x0, y0, x1, y1, r=10, fill=fill or self.colors['paper'],
                                outline=self.colors['line'])
        self.home_canvas.tag_lower(item)

    def _hc_progress(self, x0, y, x1, percent):
        c = self.home_canvas
        c.create_rectangle(x0, y, x1, y + 8, fill=self.colors['sage'], outline='')
        if percent > 0:
            c.create_rectangle(x0, y, x0 + (x1 - x0) * min(100, percent) / 100, y + 8,
                               fill=self.colors['green'], outline='')
        return y + 8

    def _hc_button(self, x, y, text, action=None, kind='primary', anchor='nw', width=None):
        """Clickable rounded button. Returns (x0, y0, x1, y1). action=None draws it disabled."""
        c = self.home_canvas
        font = tkfont.nametofont('TkDefaultFont')
        w = width or font.measure(text) + 28
        h = font.metrics('linespace') + 16
        x0 = x - w if anchor.endswith('e') else x - w / 2 if anchor == 'n' else x
        x1, y1 = x0 + w, y + h
        palette = {'primary': (self.colors['green'], self.colors['hover'], '#FFFFFF'),
                   'paper': (self.colors['paper'], '#F1ECDD', self.colors['green']),
                   'soft': (self.colors['sage'], '#DCE5D3', self.colors['green'])}
        bg, hover, fg = palette[kind] if action else ('#E2E0D7', '#E2E0D7', '#77796F')
        self._home_tag_count += 1
        tag = f'homebtn{self._home_tag_count}'
        self._hc_rounded(x0, y, x1, y1, r=7, fill=bg, outline='', tags=(tag, tag + 'bg'))
        c.create_text((x0 + x1) / 2, (y + y1) / 2, text=text, font=font, fill=fg, tags=(tag,))
        if action:
            c.tag_bind(tag, '<Enter>', lambda e: (c.itemconfigure(tag + 'bg', fill=hover), c.configure(cursor='hand2')))
            c.tag_bind(tag, '<Leave>', lambda e: (c.itemconfigure(tag + 'bg', fill=bg), c.configure(cursor='')))
            c.tag_bind(tag, '<ButtonRelease-1>', lambda e: self.guard(action)())
            self._home_buttons.append((tag, action, (x0, y, x1, y1)))
        return x0, y, x1, y1

    def _home_move_focus(self, step):
        """Keyboard access: Tab / Shift-Tab walk through the Home buttons."""
        if not self._home_buttons:
            return None
        index = -1 if self._home_focus is None and step > 0 else self._home_focus
        index = len(self._home_buttons) if index is None else index + step
        if not 0 <= index < len(self._home_buttons):
            self._home_focus = None
            self.home_canvas.delete('focusring')
            return None  # Let Tab continue to the next widget.
        self._home_focus = index
        self._draw_focus_ring()
        return 'break'

    def _draw_focus_ring(self):
        c = self.home_canvas
        c.delete('focusring')
        if self._home_focus is None or self._home_focus >= len(self._home_buttons):
            return
        x0, y0, x1, y1 = self._home_buttons[self._home_focus][2]
        c.create_rectangle(x0 - 3, y0 - 3, x1 + 3, y1 + 3, outline=self.colors['clay'],
                           width=2, tags=('focusring',))
        # Scroll the focused button into view.
        total = float(c.cget('scrollregion').split()[3] or 1)
        top, bottom = (v * total for v in c.yview())
        if y0 < top or y1 > bottom:
            c.yview_moveto(max(0, (y0 - 60) / total))

    def _home_activate(self):
        if self._home_focus is not None and self._home_focus < len(self._home_buttons):
            self.guard(self._home_buttons[self._home_focus][1])()
            return 'break'
        return None

    # Data ------------------------------------------------------------------
    def _vip_progress(self, user):
        """(percent, sentence) describing the customer's VIP status."""
        if user['role'] == 'VC':
            return 100, '★ VIP member • 10% off every order.'
        if user['warnings'] >= DEMOTE_WARNINGS:
            return 0, f'VIP is paused while your account has {DEMOTE_WARNINGS} or more warnings.'
        books_needed = max(0, VIP_BOOKS + 1 - user['purchases'])
        money_needed = max(0, VIP_SPEND_CENTS - user['spent'])
        percent = min(100, 100 * max(user['purchases'] / (VIP_BOOKS + 1),
                                     user['spent'] / (VIP_SPEND_CENTS + 1)))
        books = f"{books_needed} more book{'s' if books_needed != 1 else ''}"
        money = f'{self.svc.dollars(money_needed)} more to pass {self.svc.dollars(VIP_SPEND_CENTS)}'
        return percent, f'VIP progress: buy {books}, or spend {money}, to unlock 10% off.'

    def _home_add(self, bid):
        self.add_cart(bid)
        self._home_signature = None
        self.render_home()

    def browse_category(self, category):
        for var in self.filters.values():
            var.set('')
        self.picture = ''
        self.filters['category'].set(category)
        self.new_search()
        self.tabs.select(self.frames['Catalog'])

    def render_home(self):
        if not hasattr(self, 'home_canvas'):
            self.make_home()
        s = self.svc.store.snapshot()
        user = self.svc.me()
        uid = user['id'] if user else self.svc.session.visitor_id
        customer = bool(user and user['role'] in ('RC', 'VC'))
        owned = self.svc.owned(s, uid)
        books = {b['id']: b for b in s['books'] if b['active']}
        hour = datetime.now().hour
        model = {
            'greeting': 'GOOD MORNING' if hour < 12 else 'GOOD AFTERNOON' if hour < 18 else 'GOOD EVENING',
            'headline': f"Welcome back, {user['name'].split()[0]}." if user else 'A story for every season.',
            'role': user['role'] if user else 'VS',
            'customer': customer,
        }
        if customer:
            model['nook_title'] = f"{user['name']}'s nook"
            model['nook_detail'] = (f"Balance {self.svc.dollars(user['balance'])}  •  {len(owned)} "
                                    f"book{'s' if len(owned) != 1 else ''} in your library  •  "
                                    f"{self._cart_summary()} in your cart")
            model['vip'] = self._vip_progress(user)
        else:
            model['nook_title'] = f"Hello, {user['name']}" if user else 'Make yourself at home'
            model['nook_detail'] = ('Store tools live in the SU Console tab.' if user else
                                    'Browse freely and preview chapter 1 of any book. Join BookNest to keep '
                                    'a library, earn VIP perks, and ask questions about the books you own.')
            model['vip'] = None
        model['reading'] = [
            (p['book_id'], books[p['book_id']]['title'], books[p['book_id']]['author'],
             p['chapter'], len(books[p['book_id']]['chapters']))
            for p in reversed(s['progress'])
            if p['user_id'] == uid and p['chapter'] > 0
            and p['book_id'] in books and books[p['book_id']]['chapters']][:3]
        model['recs'] = []
        for book, reason in self.svc.recommendations():
            rating, count = self.svc.rating(s, book['id'])
            model['recs'].append({'book': book, 'reason': reason, 'rating': rating, 'count': count,
                                  'in_cart': book['id'] in self.cart})
        model['new'] = sorted(books.values(), key=lambda b: b['created'], reverse=True)[:4]
        model['shelves'] = sorted(collections.Counter(b['category'] for b in books.values()).items())
        signature = repr(model)
        if signature == self._home_signature:
            return
        self._home_signature = signature
        self._home_model = model
        self._draw_home(model)

    # Drawing ---------------------------------------------------------------
    def _draw_home(self, model):
        c = self.home_canvas
        top = c.yview()[0]
        c.delete('all')
        c._images = []
        self._home_buttons = []
        self._home_tag_count = 0
        col = self.colors
        body = tkfont.nametofont('TkDefaultFont')
        fonts = self._display_fonts
        W = max(620, c.winfo_width() if c.winfo_width() > 1 else 1060) - 4
        y = 0

        # Hero banner with the reading-nook illustration.
        wide = W >= 940
        text_w = W - 48 - (330 if wide else 0)
        ty = self._hc_text(24, 20, f"{model['greeting']}  •  WELCOME TO YOUR READING ROOM",
                           fonts['eyebrow'], col['green'])
        ty = self._hc_text(24, ty + 8, model['headline'], fonts['hero'], col['green'], width=text_w)
        ty = self._hc_text(24, ty + 4, 'Slow down. Find a new favorite. Stay for another chapter.',
                           body, col['ink'], width=text_w)
        bx = self._hc_button(24, ty + 14, 'Browse the shelves',
                             lambda: self.tabs.select(self.frames['Catalog']))[2]
        hero_bottom = self._hc_button(bx + 8, ty + 14, 'Ask the assistant',
                                      lambda: self.tabs.select(self.frames['Assistant']), kind='paper')[3]
        if wide:
            marker = c.create_line(0, 0, 0, 0)
            self._draw_reading_nook(c)
            self._offset_from(c, marker, W - 24 - 292, 12)
            hero_bottom = max(hero_bottom, 12 + 143)
        hero_bottom += 20
        self._hc_card(0, 0, W, hero_bottom, fill=col['sage'])
        y = hero_bottom + 24

        def section(title, subtitle=''):
            bottom = self._hc_text(0, y, title, fonts['section'], col['ink'])
            if subtitle:
                self._hc_text(W, y + 6, subtitle, body, col['muted'], anchor='ne')
            return bottom + 10

        # Your reading nook.
        y = section('Your reading nook')
        side = 170
        left_w = W - 32 - side - 16
        cy = self._hc_text(16, y + 16, model['nook_title'], fonts['book'], col['ink'], width=left_w)
        cy = self._hc_text(16, cy + 4, model['nook_detail'], body, col['muted'], width=left_w)
        if model['vip']:
            percent, text = model['vip']
            cy = self._hc_progress(16, cy + 12, 16 + left_w, percent)
            cy = self._hc_text(16, cy + 6, text, body, col['muted'], width=left_w)
        if model['customer']:
            actions = [('My account', lambda: self.tabs.select(self.frames['My Account'])),
                       ('View cart', lambda: self.tabs.select(self.frames['Cart']))]
        elif model['role'] == 'VS':
            actions = [('Join BookNest', self.register), ('Face login', self.login)]
        else:
            actions = []
        by = y + 16
        for i, (label, action) in enumerate(actions):
            by = self._hc_button(W - 16, by, label, action, kind='primary' if i == 0 and not model['customer'] else 'soft',
                                 anchor='ne', width=side)[3] + 6
        bottom = max(cy, by) + 16
        self._hc_card(0, y, W, bottom)
        y = bottom + 26

        # Continue reading.
        if model['reading']:
            y = section('Continue reading', 'Pick up where you left off')
            for bid, title, author, chapter, total in model['reading']:
                cy = self._hc_text(16, y + 12, title, fonts['book'], col['ink'], width=W - 220)
                cy = self._hc_text(16, cy + 2, f'{author}  •  Finished chapter {chapter} of {total}',
                                   body, col['muted'])
                cy = self._hc_progress(16, cy + 8, W - 200, 100 * chapter / total)
                by = self._hc_button(W - 16, y + 12, 'Keep reading',
                                     lambda b=bid: self.detail(b, open_read=True), kind='soft', anchor='ne')[3]
                bottom = max(cy, by) + 12
                self._hc_card(0, y, W, bottom)
                y = bottom + 8
            y += 18

        # Recommendations.
        y = section('Your next chapter', 'A few books to get lost in')
        if not model['recs']:
            y = self._hc_text(0, y, 'Your next discovery is waiting in the Catalog.', body, col['muted']) + 26
        for index, rec in enumerate(model['recs']):
            book = rec['book']
            self._paint_cover(c, book, index, x=16, y=y + 16)
            tx, side = 16 + 82 + 20, 150
            text_w = W - tx - side - 32
            cy = self._hc_text(tx, y + 16, book['category'].upper(), fonts['eyebrow'], col['clay'])
            cy = self._hc_text(tx, cy + 5, book['title'], fonts['book'], col['ink'], width=text_w)
            rating = f"{rec['rating']:.1f}/5 · {rec['count']} reviews" if rec['count'] else 'No reviews yet'
            cy = self._hc_text(tx, cy + 3, f"{book['author']}  ·  {rating}", body, col['muted'], width=text_w)
            cy = self._hc_text(tx, cy + 8, rec['reason'], body, col['muted'], width=text_w)
            py = self._hc_text(W - 16, y + 16, self.svc.dollars(book['price']), fonts['price'], col['green'], anchor='ne')
            by = self._hc_button(W - 16, py + 14, 'Explore book', lambda b=book['id']: self.detail(b),
                                 anchor='ne', width=side)[3]
            if rec['in_cart']:
                label, action = '✓ In your cart', None
            elif model['customer']:
                label, action = 'Add to cart', lambda b=book['id']: self._home_add(b)
            else:
                label, action = 'Log in to buy', None
            by = self._hc_button(W - 16, by + 6, label, action, kind='soft', anchor='ne', width=side)[3]
            bottom = max(cy, y + 16 + 116, by) + 16
            self._hc_card(0, y, W, bottom)
            y = bottom + 12
        y += 14

        # New on the shelves: four columns of equal height.
        if model['new']:
            y = section('New on the shelves', 'Fresh arrivals')
            gap = 12
            col_w = (W - gap * 3) / 4
            bottoms = []
            for i, book in enumerate(model['new']):
                x0 = i * (col_w + gap)
                mid = x0 + col_w / 2
                self._paint_cover(c, book, i + 1, x=mid - 41, y=y + 14)
                cy = self._hc_text(mid, y + 14 + 116 + 10, book['title'], fonts['shelf'], col['ink'],
                                   width=col_w - 24, anchor='n', justify='center')
                cy = self._hc_text(mid, cy + 2, book['author'], body, col['muted'],
                                   width=col_w - 24, anchor='n', justify='center')
                bottoms.append(cy)
            button_y = max(bottoms) + 10
            for i, book in enumerate(model['new']):
                x0 = i * (col_w + gap)
                bottom = self._hc_button(x0 + col_w / 2, button_y, 'Explore',
                                         lambda b=book['id']: self.detail(b), kind='soft', anchor='n')[3] + 12
                self._hc_card(x0, y, x0 + col_w, bottom)
            y = bottom + 26

        # Browse by shelf: category shortcuts.
        if model['shelves']:
            y = section('Browse by shelf', 'Jump straight to a category')
            gap = 8
            chip_w = (W - gap * 3) / 4
            for i, (category, count) in enumerate(model['shelves']):
                row, column = divmod(i, 4)
                bottom = self._hc_button(column * (chip_w + gap), y + row * 46, f'{category}  ·  {count}',
                                         lambda cat=category: self.browse_category(cat),
                                         kind='soft', width=chip_w)[3]
            y = bottom + 24

        y = self._hc_text(W / 2, y, 'Take your time. Every book here will still be here tomorrow.',
                          body, col['muted'], anchor='n') + 28
        c.configure(scrollregion=(0, 0, W, y))
        c.yview_moveto(top)
        if self._home_focus is not None:
            self._home_focus = min(self._home_focus, len(self._home_buttons) - 1) if self._home_buttons else None
            self._draw_focus_ring()

    def _pointer_over_home(self, event):
        canvas = getattr(self, 'home_canvas', None)
        if canvas is None or not canvas.winfo_ismapped():
            return None
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            return None  # Pointer is over a popup tkinter does not track.
        path = str(canvas)
        if widget is None or not (str(widget) == path or str(widget).startswith(path + '.')):
            return None
        return canvas

    def _route_touchpad(self, event):
        """Two-finger touchpad scrolling over Home: move by the exact pixel distance."""
        canvas = self._pointer_over_home(event)
        if canvas is None:
            return
        _dx, dy = (int(v) for v in self.tk.splitlist(self.tk.call('tk::PreciseScrollDeltas', event.delta)))
        region = canvas.cget('scrollregion').split()
        total = float(region[3]) if len(region) == 4 else 0
        if dy and total > canvas.winfo_height():
            top = canvas.yview()[0]
            canvas.yview_moveto(max(0.0, top - dy / total))

    def _route_wheel(self, event):
        """Scroll Home with the wheel from anywhere over it, not just the scrollbar."""
        canvas = self._pointer_over_home(event)
        if canvas is None:
            return
        if getattr(event, 'num', None) in (4, 5):
            step = -3 if event.num == 4 else 3
        elif abs(event.delta) >= 120:
            step = -3 * int(event.delta / 120)
        else:
            step = -1 if event.delta > 0 else 1 if event.delta < 0 else 0
        top, bottom = canvas.yview()
        if top > 0 or bottom < 1:
            canvas.yview_scroll(step, 'units')

    def make_catalog(self):
        frame = self.frames['Catalog']
        bar = ttk.Frame(frame)
        bar.pack(fill='x')
        self.filters = {}
        for key, label, width in [('query', 'Keywords', 24), ('category', 'Category', 14), ('author', 'Author', 14), ('year', 'Year prefix', 9)]:
            ttk.Label(bar, text=label).pack(side='left', padx=3)
            var = tk.StringVar()
            self.filters[key] = var
            entry = ttk.Entry(bar, textvariable=var, width=width)
            entry.pack(side='left')
            entry.bind('<Return>', self.guard(lambda e: self.new_search()))
        self.sort = tk.StringVar(value='title')
        sort_box = ttk.Combobox(frame, textvariable=self.sort, values=['title', 'price', 'rating', 'popularity', 'new arrivals'], state='readonly')
        sort_box.pack(anchor='w', pady=8)
        sort_box.bind('<<ComboboxSelected>>', self.guard(lambda e: self.new_search()))
        actions = ttk.Frame(frame)
        actions.pack(fill='x')
        for text, action in [('Search', self.new_search), ('Attach cover image', self.pick_picture), ('Clear filters', self.clear_filters), ('Previous', lambda: self.paginate(-1)), ('Next', lambda: self.paginate(1))]:
            ttk.Button(actions, text=text, command=self.guard(action)).pack(side='left', padx=(0, 5))
        self.catalog_info = ttk.Label(frame)
        self.catalog_info.pack(anchor='w', pady=8)
        self.book_tree = self.tree(frame, ('Title', 'Author', 'Category', 'Year', 'Price', 'Rating', 'Availability'))
        self.book_tree.configure(selectmode='extended')  # Ctrl/Shift+click to pick several
        self.book_tree.bind('<Double-1>', self.guard(lambda e: self.open_selected()))
        self.book_tree.bind('<Return>', self.guard(lambda e: self.open_selected()))
        buttons = ttk.Frame(frame)
        buttons.pack(fill='x', pady=8)
        ttk.Button(buttons, text='Open selected book', command=self.guard(self.open_selected)).pack(side='right')
        ttk.Button(buttons, text='Add selected to cart', command=self.guard(self.add_selected_to_cart)).pack(side='right', padx=8)

    def add_selected_to_cart(self):
        selected = self.book_tree.selection()
        if not selected:
            raise ValueError('Select one or more books first (Ctrl+click to pick several).')
        added = [bid for bid in selected if self.add_cart(bid, announce=False)]
        skipped = len(selected) - len(added)
        message = f"Added {len(added)} book{'s' if len(added) != 1 else ''} to your cart" if added else 'Nothing new added'
        if skipped:
            message += f" • {skipped} already in your cart"
        self.notify(f'{message} • Cart: {self._cart_summary()}')

    def tree(self, frame, columns):
        container = ttk.Frame(frame)
        container.pack(fill='both', expand=True)
        tree = ttk.Treeview(container, columns=columns, show='headings', selectmode='browse')
        for name in columns:
            tree.heading(name, text=name)
            tree.column(name, width=110, minwidth=65)
        scrollbar = ttk.Scrollbar(container, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        return tree

    def new_search(self):
        self.page = 0
        self.search()

    def pick_picture(self):
        path = filedialog.askopenfilename(filetypes=[('Images', '*.png *.jpg *.jpeg *.webp')], parent=self)
        if path:
            self.picture = path
            self.new_search()

    def clear_filters(self):
        for var in self.filters.values():
            var.set('')
        self.picture = ''
        self.new_search()

    def paginate(self, delta):
        self.page = max(0, self.page + delta)
        self.search()
    def search(self):
        books, count = self.svc.catalog(**{k: v.get() for k, v in self.filters.items()}, sort=self.sort.get(), page=self.page, picture=self.picture)
        if self.page and self.page * 20 >= count:
            self.page = max(0, (count-1)//20)
            return self.search()
        selected = self.book_tree.selection()
        self.book_tree.delete(*self.book_tree.get_children())
        for b in books:
            self.book_tree.insert('', 'end', iid=b['id'], values=(b['title'], b['author'], b['category'], b['year'], self.svc.dollars(b['price']), f"{b['rating']:.1f} ({b['rating_count']})", 'Unavailable' if b['order_list'] == 'no-order' else 'In cart ✓' if b['id'] in self.cart else 'Available'))
        # Keep the selection across refreshes so SU actions still target it.
        kept = [bid for bid in selected if self.book_tree.exists(bid)]
        if kept:
            self.book_tree.selection_set(kept)
        self.catalog_info.configure(text=f'{count} books • Page {self.page+1}' + (' • Perceptual cover search: nearest results' if self.picture else ''))

    def open_selected(self):
        selected = self.book_tree.selection()
        if selected:
            self.detail(selected[0])

# Detail Window
# Ask-the-Book feature contains a spoiler shield
    def detail(self, bid, open_ask=False, open_read=False):
        book = self.svc.view(bid)
        window = tk.Toplevel(self)
        window.title(book['title'])
        window.geometry('800x740')
        tabs = ttk.Notebook(window)
        tabs.pack(fill='both', expand=True, padx=12, pady=12)
        info = ttk.Frame(tabs, padding=12)
        tabs.add(info, text='Book & reviews')
        ttk.Label(info, text=book['title'], font=self._display_fonts['hero'], wraplength=700).pack(anchor='w')
        ttk.Label(info, text=f"{book['author']} • {book['category']} • {book['year']} • {self.svc.dollars(book['price'])}").pack(anchor='w', pady=8)
        if book.get('cover'):
            try:
                from PIL import Image, ImageTk
                with Image.open(self.svc.store.root / book['cover']) as image:
                    image.thumbnail((100, 140))
                    photo = ImageTk.PhotoImage(image, master=window)
                label = ttk.Label(info, image=photo)
                label.image = photo
                label.pack(anchor='w')
            except (ImportError, OSError, ValueError):
                pass
        ttk.Label(info, text=book['description'], wraplength=700).pack(anchor='w', pady=8)
        ttk.Label(info, text=f"Rating: {book['rating']:.1f}/5 • {book['rating_count']} reviews • {book['order_list'] or 'Available'}").pack(anchor='w')
        buy_row = ttk.Frame(info)
        buy_row.pack(anchor='w', pady=8)
        buy = ttk.Button(buy_row)
        buy.pack(side='left')
        cart_note = ttk.Label(buy_row, style='Muted.TLabel')
        cart_note.pack(side='left', padx=10)

        def show_cart():
            self.tabs.select(self.frames['Cart'])
            self.lift()
            self.focus_force()

        def update_buy_button():
            me = self.svc.me()
            owned = me and bid in self.svc.owned(self.svc.store.snapshot(), me['id'])
            if book['order_list'] == 'no-order':
                buy.configure(text='Not available to order', command=lambda: None)
                buy.state(['disabled'])
            elif owned:
                buy.configure(text='✓ In your library', command=lambda: None)
                buy.state(['disabled'])
            elif bid in self.cart:
                buy.configure(text='✓ In your cart • View cart', style='Soft.TButton', command=show_cart)
                buy.state(['!disabled'])
                cart_note.configure(text=f'Cart: {self._cart_summary()}')
            else:
                buy.configure(text='Add to cart', style='TButton', command=self.guard(add))
                buy.state(['!disabled'])
                cart_note.configure(text='')

        def add():
            self.add_cart(bid)
            update_buy_button()

        update_buy_button()
        reviews = tk.Text(info, height=8, wrap='word')
        reviews.pack(fill='both', expand=True)
        for r in book['reviews']:
            reviews.insert('end', f"{r['name']} • {r['stars']}/5 {'• Verified purchase' if r['weight'] == 2 else ''}\n{r['comment']}\n\n")
        reviews.configure(state='disabled')
        stars = tk.StringVar(value='5')
        ttk.Combobox(info, textvariable=stars, values=['1', '2', '3', '4', '5'], state='readonly', width=5).pack(anchor='w', pady=6)
        comment = tk.Text(info, height=3, wrap='word')
        comment.pack(fill='x')
        def post():
            ok = self.svc.review(bid, int(stars.get()), comment.get('1.0', 'end-1c'))
            messagebox.showinfo('Review', 'Review saved.' if ok else 'Review blocked; one warning recorded.', parent=window)
            window.destroy()
            self.refresh()
        ttk.Button(info, text='Post / update review', command=self.guard(post)).pack(anchor='e', pady=6)
        if book['chapters']:
            ask = ttk.Frame(tabs, padding=12)
            tabs.add(ask, text='Ask-the-Book')
            if open_ask:
                tabs.select(ask)
            ttk.Label(ask, text='Spoiler Shield • Set the last chapter you have finished.').pack(anchor='w')
            progress = tk.IntVar(value=self.ai.progress(bid))
            tk.Scale(ask, variable=progress, from_=0, to=len(book['chapters']), orient='horizontal', resolution=1).pack(fill='x')
            question = tk.StringVar()
            ask_row = ttk.Frame(ask)
            ask_row.pack(fill='x', pady=8)
            question_entry = ttk.Entry(ask_row, textvariable=question)
            question_entry.pack(side='left', fill='x', expand=True)
            ask_button = ttk.Button(ask_row, text='Ask about completed chapters')
            ask_button.pack(side='left', padx=(6, 0))
            answer = tk.Text(ask, wrap='word', height=15, state='disabled')
            answer.pack(fill='both', expand=True)

            def send():
                q, n = question.get(), progress.get()
                if not q.strip():
                    raise ValueError('Type a question first.')
                self.worker(lambda: self.ai.ask_book(bid, n, q),
                            lambda text: self.write(answer, text),
                            refresh=False, status='Reading your completed chapters…')
            question_entry.bind('<Return>', self.guard(lambda e: send()))
            ask_button.configure(command=self.guard(send))
            actions = ttk.Frame(ask)
            actions.pack(fill='x')
            for label, prompt in [('Recap', 'Recap so far'), ("Who's who", 'Describe the characters introduced so far'), ('Quiz me', 'Create 5 questions using only the supplied passages'), ('Explain passage', 'Explain this passage from completed chapters: ')]:
                def use_prompt(p=prompt):
                    question.set(p)
                    question_entry.focus_set()
                    question_entry.icursor('end')
                ttk.Button(actions, text=label, command=use_prompt).pack(side='left', padx=3)
            ttk.Button(actions, text='Read answer aloud', command=self.guard(lambda: self.read_aloud(answer.get('1.0', 'end')))).pack(side='left', padx=3)

            reader = ttk.Frame(tabs, padding=(12, 10))
            tabs.insert(1, reader, text='Read')
            preview = self._build_reader(reader, bid, book, progress)
            ttk.Button(buy_row, text='Read free preview' if preview else 'Read the book', style='Soft.TButton',
                       command=lambda: tabs.select(reader)).pack(side='left', padx=(8, 0), before=cart_note)
            if open_read:
                tabs.select(reader)

    def _build_reader(self, frame, bid, book, progress_var):
        """A paged reading view: one chapter at a time, scrollable, with progress saved."""
        c = self.colors
        _, readable, preview = self.svc.reading_access(self.svc.store.snapshot(), bid)
        chapters = book['chapters']
        total = len(chapters)
        names = [f"{ch['number']}.  {ch.get('title') or 'Chapter %d' % ch['number']}" for ch in chapters[:readable]]
        size = getattr(self, '_reader_size', 13)
        body_font = tkfont.Font(frame, family=self._heading_family, size=size)
        title_font = tkfont.Font(frame, family=self._heading_family, size=size + 6, weight='bold')
        note_font = tkfont.Font(frame, family=self._heading_family, size=size - 1, slant='italic')

        bar = ttk.Frame(frame)
        bar.pack(fill='x', pady=(0, 6))
        prev_button = ttk.Button(bar, text='◀ Previous', style='Soft.TButton')
        prev_button.pack(side='left')
        choice = tk.StringVar()
        picker = ttk.Combobox(bar, textvariable=choice, values=names, state='readonly', width=42)
        picker.pack(side='left', padx=8)
        next_button = ttk.Button(bar)
        next_button.pack(side='left')
        status = ttk.Label(frame, style='Muted.TLabel')
        status.pack(fill='x', pady=(0, 6))

        page = ttk.Frame(frame)
        page.pack(fill='both', expand=True)
        text = tk.Text(page, wrap='word', padx=40, pady=26, font=body_font, spacing2=4, spacing3=14,
                       cursor='arrow', highlightthickness=0, state='disabled')
        scroll = ttk.Scrollbar(page, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        text.pack(side='left', fill='both', expand=True)
        text.tag_configure('title', font=title_font, justify='center', spacing1=6, spacing3=26)
        text.tag_configure('note', font=note_font, foreground=c['muted'], justify='center', spacing1=18)
        current = {'n': 1}

        def show(n):
            data = self.svc.read_chapter(bid, n)
            current['n'] = n
            text.configure(state='normal')
            text.delete('1.0', 'end')
            text.insert('end', data['title'] + '\n', 'title')
            text.insert('end', '\n'.join(data['paragraphs']) + '\n')
            if preview and n == readable:
                text.insert('end', '— End of the free preview. Buy this book to keep reading. —', 'note')
            elif n == total:
                text.insert('end', '— The End —', 'note')
            text.configure(state='disabled')
            text.yview_moveto(0)
            text.focus_set()   # Page Up/Down, arrows, and the wheel scroll the page.
            choice.set(names[n - 1])
            prev_button.state(['!disabled'] if n > 1 else ['disabled'])
            if n < readable:
                next_button.configure(text='Next chapter ▶', style='TButton')
            elif n == total:
                next_button.configure(text='✓ Finished the book', style='TButton')
            else:
                next_button.configure(text='Add to cart to keep reading', style='TButton')
            done = progress_var.get()
            status.configure(text=f'Chapter {n} of {total}' + ('  •  Free preview' if preview else '')
                             + (f'  •  Finished up to chapter {done}' if done else ''))

        def finish():
            n = current['n']
            done = self.svc.finish_chapter(bid, n)
            if done > progress_var.get():
                progress_var.set(done)   # Ask-the-Book's Spoiler Shield follows your reading.
                self._stale.update({'Home', 'My Account'})
            if n < readable:
                show(n + 1)
            elif n == total:
                show(n)
                self.notify(f"You finished “{book['title']}”. Lovely reading!")
            else:
                show(n)
                self.add_cart(bid)

        def resize(delta):
            new = min(24, max(10, body_font.cget('size') + delta))
            self._reader_size = new
            body_font.configure(size=new)
            title_font.configure(size=new + 6)
            note_font.configure(size=new - 1)

        prev_button.configure(command=self.guard(lambda: show(current['n'] - 1)))
        next_button.configure(command=self.guard(finish))
        picker.bind('<<ComboboxSelected>>', self.guard(lambda e: show(names.index(choice.get()) + 1)))
        ttk.Button(bar, text='A+', width=3, style='Soft.TButton', command=lambda: resize(1)).pack(side='right')
        ttk.Button(bar, text='A−', width=3, style='Soft.TButton', command=lambda: resize(-1)).pack(side='right', padx=4)
        show(min(max(progress_var.get() + 1, 1), readable))
        return preview

    def write(self, widget, text):
        if widget.winfo_exists():
            widget.configure(state='normal')
            widget.insert('end', text + '\n\n')
            widget.see('end')
            widget.configure(state='disabled')

    def read_aloud(self, text):
        binary = shutil.which('espeak-ng') or shutil.which('espeak')
        if not binary:
            raise ValueError('Install espeak-ng to enable offline read aloud on this machine.')
        if not text.strip():
            raise ValueError('There is no answer to read yet.')
        self.worker(lambda: subprocess.Popen([binary, '--stdin'], stdin=subprocess.PIPE).communicate(text.encode()),
                    refresh=False, status='Reading aloud…')

# Cart and Checkout tab
    def add_cart(self, bid, announce=True):
        """Add a book to the cart; returns True when it was newly added."""
        s = self.svc.store.snapshot()
        user = self.svc._actor(s)
        if not user or user['role'] not in ('RC', 'VC'):
            raise ValueError('Log in as a customer (Face login or Join BookNest) to add books to your cart.')
        book = self.svc._book(s, bid)
        if bid in self.svc.owned(s, user['id']):
            raise ValueError(f"“{book['title']}” is already in your library.")
        if self.svc.order_list(s, book) == 'no-order':
            raise ValueError(f"“{book['title']}” is not available to order.")
        if bid in self.cart:
            if announce:
                self.notify(f"“{book['title']}” is already in your cart • Cart: {self._cart_summary()}")
            return False
        self.cart.append(bid)
        self._cart_changed()
        if announce:
            self.notify(f"✓ Added “{book['title']}” to your cart • Cart: {self._cart_summary()}")
        return True

    def _cart_summary(self):
        n = len(self.cart)
        return f"{n} book{'s' if n != 1 else ''}"

    def _cart_changed(self):
        """Update every place that shows the cart: tab badge, catalog rows, cart tab."""
        self.tabs.tab(self.frames['Cart'], text=f'Cart ({len(self.cart)})' if self.cart else 'Cart')
        for bid in self.book_tree.get_children():
            current = self.book_tree.set(bid, 'Availability')
            if current != 'Unavailable':
                self.book_tree.set(bid, 'Availability', 'In cart ✓' if bid in self.cart else 'Available')
        self.render_cart()
        self._home_signature = None  # Recommendation buttons show "In your cart".
        if self._current_tab() == 'Home':
            self.render_home()
        else:
            getattr(self, '_stale', set()).add('Home')

    def notify(self, message, ms=3500):
        """Show a highlighted message in the status bar for a few seconds."""
        self.status.set(message)
        self.status_label.configure(style='Notice.TLabel')
        if self._notice_job:
            self.after_cancel(self._notice_job)
        def reset():
            self._notice_job = None
            if self.status_label.winfo_exists():
                self.status_label.configure(style='Muted.TLabel')
        self._notice_job = self.after(ms, reset)

    def _sync_tree(self, tree, rows):
        """Replace a Treeview's rows only when they differ from what is shown."""
        rows = [(iid, tuple(str(v) for v in values)) for iid, values in rows]
        if getattr(tree, '_booknest_rows', None) == rows:
            return
        tree._booknest_rows = rows
        selected = tree.selection()
        tree.delete(*tree.get_children())
        for iid, values in rows:
            tree.insert('', 'end', iid=iid, values=values)
        kept = [iid for iid in selected if tree.exists(iid)]
        if kept:
            tree.selection_set(kept)

    def make_cart(self):
        frame = self.frames['Cart']
        c = self.cart_ui = {'hint': tk.StringVar(), 'totals': tk.StringVar()}
        ttk.Label(frame, text='Your cart', style='Section.TLabel').pack(anchor='w')
        ttk.Label(frame, textvariable=c['hint'], style='Muted.TLabel').pack(anchor='w', pady=(2, 10))
        bottom = ttk.Frame(frame)
        bottom.pack(side='bottom', fill='x', pady=(10, 0))
        ttk.Label(bottom, text='An unaffordable checkout deducts a $1 fine. A negative balance suspends the account.',
                  style='Muted.TLabel').pack(side='bottom', anchor='w', pady=(10, 0))
        c['remove'] = ttk.Button(bottom, text='Remove selected', style='Soft.TButton',
                                 command=self.guard(self.remove_selected_from_cart))
        c['remove'].pack(side='left')
        c['confirm'] = ttk.Button(bottom, text='Confirm purchase', command=self.guard(self.checkout))
        c['confirm'].pack(side='right')
        ttk.Label(bottom, textvariable=c['totals'], style='Section.TLabel').pack(side='right', padx=16)
        tree = c['tree'] = self.tree(frame, ('Title', 'Author', 'Price'))
        tree.configure(selectmode='extended')
        tree.bind('<Delete>', self.guard(lambda e: self.remove_selected_from_cart()))
        tree.bind('<Double-1>', self.guard(lambda e: tree.selection() and self.detail(tree.selection()[0])))

    def render_cart(self):
        if not hasattr(self, 'cart_ui'):
            self.make_cart()
        c = self.cart_ui
        user = self.svc.me()
        customer = bool(user and user['role'] in ('RC', 'VC'))
        lookup = {b['id']: b for b in self.svc.store.snapshot()['books']}
        items = [lookup[bid] for bid in self.cart if bid in lookup]
        self._sync_tree(c['tree'], [(b['id'], (b['title'], b['author'], self.svc.dollars(b['price'])))
                                    for b in items])
        subtotal = sum(b['price'] for b in items)
        vip = customer and user['role'] == 'VC'
        total = int((Decimal(subtotal) * Decimal('.9')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) if vip else subtotal
        if vip and items:
            c['totals'].set(f'{self.svc.dollars(subtotal)}  −10% VIP  =  {self.svc.dollars(total)}')
        else:
            c['totals'].set(f'Total {self.svc.dollars(total)}')
        if not customer:
            c['hint'].set('Log in as a customer to fill your cart and check out.')
        elif not items:
            c['hint'].set('Your cart is empty. Add books from Home, the Catalog, or any book page.')
        else:
            hint = f"{len(items)} book{'s' if len(items) != 1 else ''} ready  •  Balance {self.svc.dollars(user['balance'])}"
            if total > user['balance']:
                hint += '  •  Not enough balance: deposit first or a $1 fine applies.'
            c['hint'].set(hint + '  •  Select a row and press Delete to remove it.')
        c['confirm'].state(['!disabled'] if customer and items else ['disabled'])
        c['remove'].state(['!disabled'] if items else ['disabled'])

    def remove_selected_from_cart(self):
        selected = self.cart_ui['tree'].selection()
        if not selected:
            raise ValueError('Select a book in your cart first.')
        for bid in selected:
            if bid in self.cart:
                self.cart.remove(bid)
        self._cart_changed()
        self.notify(f"Removed {len(selected)} book{'s' if len(selected) != 1 else ''} • Cart: {self._cart_summary()}")

    def remove_cart(self, bid):
        self.cart.remove(bid)
        self._cart_changed()
        self.notify(f'Removed from cart • Cart: {self._cart_summary()}')

    def checkout(self):
        result = self.svc.checkout(self.cart)
        if result['ok'] or not self.svc.me():
            self.cart.clear()
        messagebox.showinfo('Checkout', result['message'], parent=self)
        self.refresh()

# Account tab [customer only] - built once, updated in place
    def make_account(self):
        frame = self.frames['My Account']
        a = self.account_ui = {'header': tk.StringVar(), 'stats': tk.StringVar(), 'vip': tk.StringVar()}
        guest = a['guest'] = ttk.Frame(frame)
        ttk.Label(guest, text='Your account lives here', style='Section.TLabel').pack(anchor='w')
        ttk.Label(guest, text='Log in as a customer to manage your balance, library, and history.',
                  style='Muted.TLabel').pack(anchor='w', pady=(4, 12))
        row = ttk.Frame(guest)
        row.pack(anchor='w')
        ttk.Button(row, text='Join BookNest', command=self.guard(self.register)).pack(side='left')
        ttk.Button(row, text='Face login', style='Soft.TButton',
                   command=self.guard(self.login)).pack(side='left', padx=8)

        member = a['member'] = ttk.Frame(frame)
        top = ttk.Frame(member)
        top.pack(fill='x')
        top.columnconfigure(0, weight=1)
        ttk.Label(top, textvariable=a['header'], style='Section.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(top, textvariable=a['stats'], style='Muted.TLabel').grid(row=1, column=0, sticky='w', pady=(4, 0))
        a['vip_bar'] = ttk.Progressbar(top, maximum=100, style='Cozy.Horizontal.TProgressbar')
        a['vip_bar'].grid(row=2, column=0, sticky='ew', pady=(10, 2))
        ttk.Label(top, textvariable=a['vip'], style='Muted.TLabel').grid(row=3, column=0, sticky='w')
        ttk.Button(top, text='Deposit funds', command=self.guard(self.deposit_funds)).grid(
            row=0, column=1, rowspan=2, sticky='ne', padx=(16, 0))
        panes = ttk.Frame(member)
        panes.pack(fill='both', expand=True, pady=(16, 0))
        panes.columnconfigure(0, weight=1, uniform='panes')
        panes.columnconfigure(1, weight=1, uniform='panes')
        panes.rowconfigure(1, weight=1)
        ttk.Label(panes, text='My library  ·  double-click to open', style='Section.TLabel').grid(row=0, column=0, sticky='w')
        ttk.Label(panes, text='Transaction history', style='Section.TLabel').grid(row=0, column=1, sticky='w', padx=(16, 0))
        left, right = ttk.Frame(panes), ttk.Frame(panes)
        left.grid(row=1, column=0, sticky='nsew', pady=(8, 0))
        right.grid(row=1, column=1, sticky='nsew', padx=(16, 0), pady=(8, 0))
        library = a['library'] = self.tree(left, ('Title', 'Author', 'Reading'))
        open_book = self.guard(lambda e=None: library.selection() and self.detail(library.selection()[0]))
        library.bind('<Double-1>', open_book)
        library.bind('<Return>', open_book)
        a['ledger'] = self.tree(right, ('Date', 'Event', 'Amount', 'Balance'))

    def render_account(self):
        if not hasattr(self, 'account_ui'):
            self.make_account()
        a = self.account_ui
        user = self.svc.me()
        if not (user and user['role'] in ('RC', 'VC')):
            a['member'].pack_forget()
            a['guest'].pack(fill='both', expand=True)
            return
        a['guest'].pack_forget()
        a['member'].pack(fill='both', expand=True)
        data = self.svc.account()
        s = self.svc.store.snapshot()
        role = 'VIP customer' if user['role'] == 'VC' else 'Registered customer'
        a['header'].set(f"{user['name']}  •  {role}  •  {self.svc.dollars(user['balance'])}")
        a['stats'].set(f"Warnings: {user['warnings']}  •  Books purchased: {user['purchases']}  •  "
                       f"Spent: {self.svc.dollars(user['spent'])}")
        percent, text = self._vip_progress(user)
        a['vip_bar'].configure(value=percent)
        a['vip'].set(text)
        progress = {p['book_id']: p['chapter'] for p in s['progress'] if p['user_id'] == user['id']}
        def reading(book):
            if not book.get('chapters'):
                return 'No full text'
            done = progress.get(book['id'], 0)
            return f"Chapter {done} of {len(book['chapters'])}" if done else 'Not started'
        self._sync_tree(a['library'], [(b['id'], (b['title'], b['author'], reading(b)))
                                       for b in data['library']])
        self._sync_tree(a['ledger'], [(row['id'], (row['time'][:16].replace('T', ' '), row['kind'],
                                                   self.svc.dollars(row['delta']), self.svc.dollars(row['balance'])))
                                      for row in reversed(data['ledger'])])

    def deposit_funds(self):
        value = simpledialog.askstring('Deposit', 'Simulated deposit, $1–$1,000:', parent=self)
        if value:
            self.svc.deposit(value)
            self.refresh()
            self.notify(f"Deposit received • New balance {self.svc.dollars(self.svc.me()['balance'])}")

    def make_chat(self):
        frame = self.frames['Assistant']
        ttk.Label(frame, text='Ask about the store, books, or your account. Answers show their source.').pack(anchor='w')
        self.chat_output = tk.Text(frame, wrap='word', state='disabled')
        self.ollama_status = None
        self.tabs.bind('<<NotebookTabChanged>>', self.on_tab_changed)
        self.chat_output.pack(fill='both', expand=True, pady=8)
        self.chat_question = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.chat_question)
        entry.pack(fill='x')
        entry.bind('<Return>', self.guard(lambda e: self.send_chat()))
        ttk.Button(frame, text='Send', command=self.guard(self.send_chat)).pack(anchor='e', pady=8)

    def on_tab_changed(self, event=None):
        try:
            self._render_current_tab()
        except Exception as exc:
            messagebox.showerror('BookNest', str(exc), parent=self)
        if self.tabs.select() != str(self.frames['Assistant']):
            return
        def check():
            running = self.ai.ollama_running()
            self.messages.put(('call', lambda: self.show_ollama_status(running)))
        threading.Thread(target=check, daemon=True).start()

    def show_ollama_status(self, running):
        if running == self.ollama_status:
            return  # only print when the status changes
        self.ollama_status = running
        if running:
            self.write(self.chat_output, 'Welcome to BookNest! Ollama is running. '
                       'Ask me about books, store policies, or your account.')
        else:
            self.write(self.chat_output, 'Run ollama first! (In a terminal: ollama serve) '
                       'Until then, answers use RAG-only mode.')
                    
# AI chat
    def send_chat(self):
        question = self.chat_question.get()
        if not question.strip():
            return
        if self.busy:
            self.status.set('Please wait for the current answer.')
            return
        self.chat_question.set('')
        self.write(self.chat_output, 'You: ' + question)
        self.worker(lambda: self.ai.chat(question),
                    lambda answer: self.write(self.chat_output, answer),
                    refresh=False, status='Thinking…')

    def make_admin(self):
        frame = self.frames['SU Console']
        for label, action in [('Add book', self.edit_book), ('Edit selected catalog book', lambda: self.edit_book(True)),
             ('Deactivate selected catalog book', self.deactivate), ('Override selected book list', self.override),
             ('Manage taboo words', self.taboo), ('Accounts / reopen / biometrics', self.accounts),
             ('Reports', self.reports), ('Enroll my administrator face', lambda: self.worker(self.svc.enroll_admin)),
             ('Retrain face model', lambda: self.worker(self.retrain))]:
            ttk.Button(frame, text=label, command=self.guard(action)).pack(anchor='w', pady=4)

    def retrain(self):
        self.svc._actor(self.svc.store.snapshot(), {'SU'})
        self.svc.face.retrain()

    def selected_bid(self):
        selected = self.book_tree.selection()
        if not selected:
            raise ValueError('Select a book in Catalog first.')
        return selected[0]

# SU Console [Admin only] - add/edit books, deactivate, override, taboo words, accounts, reports
    def edit_book(self, edit=False):
        self.svc._actor(self.svc.store.snapshot(), {'SU'})
        bid = self.selected_bid() if edit else None
        book = self.svc._book(self.svc.store.snapshot(), bid) if bid else {}
        keys = ['title', 'author', 'category', 'year', 'price', 'description', 'tags']
        fields = [(k, k.replace('_', ' ').title(), str(book.get(k, '')) if k != 'price' else (f"{book['price'] / 100:.2f}" if book else '')) for k in keys]
        fields += [('cover', 'Cover image path (optional)', ''), ('figures', 'Figure image paths, separated by ;', ''), ('full_text', 'Full book text, .txt (optional; a raw Project Gutenberg download is fine)', '')]
        values = self.form('Edit book' if bid else 'Add book', fields, files={'cover', 'figures', 'full_text'})
        if values:
            values['figures'] = [v.strip() for v in values['figures'].split(';') if v.strip()]
            self.svc.save_book(values, bid)
            self.refresh()
    def deactivate(self):
        bid = self.selected_bid()
        if messagebox.askyesno('Deactivate', 'Remove this book from sale? Order history is retained.', parent=self):
            self.svc.admin_action('deactivate', bid=bid)
            self.refresh()

    def override(self):
        value = simpledialog.askstring('Order list override', 'Enter: auto, normal, to-order, or no-order', parent=self)
        if value is not None:
            value = value.strip().lower()
            self.svc.admin_action('override', bid=self.selected_bid(), value='' if value == 'auto' else value)
            self.refresh()

    def taboo(self):
        self.svc._actor(self.svc.store.snapshot(), {'SU'})
        window = tk.Toplevel(self)
        window.title('Taboo words • one per line')
        text = tk.Text(window, width=50, height=18)
        text.pack(fill='both', expand=True)
        text.insert('1.0', '\n'.join(r['word'] for r in self.svc.store.snapshot()['taboo_words']))
        remask = tk.BooleanVar()
        ttk.Checkbutton(window, text='Re-mask existing comments (no new warnings)', variable=remask).pack()
        def save():
            self.svc.admin_action('taboo', words=text.get('1.0', 'end'), remask=remask.get())
            window.destroy()
        ttk.Button(window, text='Save', command=self.guard(save)).pack(pady=8)
    def accounts(self):
        users = self.svc.admin_users()
        window = tk.Toplevel(self)
        window.title('Customer accounts')
        window.geometry('950x450')
        tree = self.tree(window, ('Username', 'Role', 'Status', 'Balance', 'Warnings', 'Reason'))
        for u in users:
            tree.insert('', 'end', iid=u['id'], values=(u['username'], u['role'], u['status'], self.svc.dollars(u['balance']), u['warnings'], u['suspension_reason']))
        def reopen():
            if tree.selection():
                amount = simpledialog.askstring('Reopen account', 'Deposit amount ($), sufficient to make balance positive:', parent=window)
                if amount:
                    self.svc.admin_action('reopen', uid=tree.selection()[0], amount=amount)
                    window.destroy()
                    self.accounts()
        def delete():
            if tree.selection() and messagebox.askyesno('Delete biometric samples', 'Delete the selected account’s face samples? The customer cannot log in until re-enrolled.', parent=window):
                uid = tree.selection()[0]
                self.worker(lambda: self.svc.admin_action('delete_biometrics', uid=uid))
        def reenroll():
            if tree.selection():
                uid = tree.selection()[0]
                def task():
                    self.svc._actor(self.svc.store.snapshot(), {'SU'})
                    self.svc.face.enroll(uid)
                    with self.svc.store.transaction() as state:
                        self.svc._actor(state, {'SU'})
                        self.svc._user(state, uid)['biometrics'] = True
                self.worker(task)
        ttk.Button(window, text='Deposit & reopen', command=self.guard(reopen)).pack(side='left', padx=8, pady=8)
        ttk.Button(window, text='Delete biometric samples', command=self.guard(delete)).pack(side='left', padx=8)
        ttk.Button(window, text='Re-enroll selected face', command=self.guard(reenroll)).pack(side='left', padx=8)

    def reports(self):
        period = simpledialog.askstring('Report period', 'day, week, month, or all:', initialvalue='all', parent=self)
        if period:
            report = self.svc.report(period.strip().lower())
            window = tk.Toplevel(self)
            window.title('Financial & moderation report • money in cents')
            text = tk.Text(window, wrap='word', width=100, height=32)
            text.pack(fill='both', expand=True)
            text.insert('1.0', json.dumps(report, indent=2))
            text.configure(state='disabled')
            def export():
                path = filedialog.asksaveasfilename(defaultextension='.json', parent=window)
                if path:
                    from pathlib import Path
                    Path(path).write_text(json.dumps(report, indent=2), encoding='utf-8')
            ttk.Button(window, text='Export JSON', command=self.guard(export)).pack(pady=8)

    def form(self, title, fields, files=None):
        window = tk.Toplevel(self)
        window.title(title)
        window.transient(self)
        variables, result, entries = {}, {}, []
        for i, (key, label, default) in enumerate(fields):
            ttk.Label(window, text=label).grid(row=i, column=0, sticky='w', padx=12, pady=6)
            var = tk.StringVar(value=default)
            variables[key] = var
            entry = ttk.Entry(window, textvariable=var, width=48)
            entry.grid(row=i, column=1, padx=12)
            entries.append(entry)
            if files and key in files:
                def pick(v=var):
                    path = filedialog.askopenfilename(parent=window)
                    if path:
                        v.set(path)
                ttk.Button(window, text='Browse', command=pick).grid(row=i, column=2, padx=8)
        def save():
            result.update({k: v.get() for k, v in variables.items()})
            window.destroy()
        ttk.Button(window, text='Continue', command=save).grid(row=len(fields), column=1, pady=12, sticky='e')
        window.bind('<Return>', lambda e: save())
        window.bind('<Escape>', lambda e: window.destroy())
        if entries:
            entries[0].focus_set()
        try:
            window.wait_visibility()
            window.grab_set()
        except tk.TclError:
            pass  # Grab can fail if the window closes first; the form still works.
        self.wait_window(window)
        return result