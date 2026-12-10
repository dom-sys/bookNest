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
        ttk.Label(self, textvariable=self.status, style='Muted.TLabel',
                  padding=(24, 8)).pack(fill='x')
        # Some fixed tabs
        self.make_catalog()
        self.make_chat()
        self.make_admin()
        self.refresh()
        # Timers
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
        canvas.delete('all')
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
        if book.get('cover'):
            try:
                from PIL import Image, ImageTk, ImageOps
                with Image.open(self.svc.store.root / book['cover']) as image:
                    image = ImageOps.contain(image.convert('RGB'), (82, 116))
                    photo = ImageTk.PhotoImage(image, master=self)
                cover.create_image(41, 58, image=photo)
                cover.image = photo
                return cover
            except (ImportError, OSError, ValueError):
                pass
        colors = ('#526E5A', '#A06B52', '#697C85')
        color = colors[index % len(colors)]
        cover.create_rectangle(2, 1, 81, 115, fill=color, outline='')
        cover.create_rectangle(9, 7, 75, 109, outline='#DFD4AF')
        cover.create_line(6, 1, 6, 115, fill='#FFFFFF', stipple='gray50')
        # Small botanical motif and the real title, rather than a fake cover image.
        cover.create_line(42, 81, 42, 60, fill='#E4D9B7', width=2)
        cover.create_oval(30, 64, 42, 72, fill='#E4D9B7', outline='')
        cover.create_oval(42, 58, 54, 66, fill='#E4D9B7', outline='')
        import textwrap
        cover_lines = textwrap.wrap(book['title'], width=12, break_long_words=False)
        cover_title = '\n'.join(cover_lines[:3])
        if len(cover_lines) > 3:
            cover_title += '...'
        cover.create_text(43, 32, text=cover_title, width=66,
                          font=(self._heading_family, 8, 'bold'), fill='#FFF7DF')
        cover.create_text(43, 96, text='BOOKNEST', font=('TkDefaultFont', 6), fill='#E4D9B7')
        return cover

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

    def worker(self, task, done=None):
        if self.busy:
            return
        self.busy = True
        self.status.set('Working… Camera windows may open separately; ESC cancels capture.')
        def run():
            try:
                result = task()
                self.messages.put(('result', (done, result)))
            except Exception as exc:
                self.messages.put(('error', str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, data = self.messages.get_nowait()
                if kind == 'call':
                    data()
                elif kind == 'confirm':
                    name, distance, event, answer = data
                    answer.append(messagebox.askyesno('Confirm identity', f'Is this you: {name}?\nRecognition distance: {distance:.1f}', parent=self))
                    event.set()
                else:
                    self.busy = False
                    self.status.set('Ready')
                    if kind == 'error':
                        messagebox.showerror('BookNest', data, parent=self)
                    else:
                        callback, result = data
                        if callback:
                            callback(result)
                    self.refresh()
        except queue.Empty:
            pass
        self.after(100, self.poll)

# Accesibility feature and activity monitors
    def idle_check(self):
        # Reading identity here would refresh the session; inspect idle time separately.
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

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

# Authentication aspects - facial rec login 
    def register(self):
        values = self.form('Join BookNest', [('username', 'Username', ''), ('name', 'Display name', ''), ('deposit', 'Opening deposit ($)', '25.00')])
        if values:
            messagebox.showinfo('Face enrollment', 'Your face images will be stored only on this computer.\nMove gently left/right and look up/down during capture.\nContinue only if you consent. ESC cancels.', parent=self)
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
        self.tabs.tab(self.frames['SU Console'], state='normal' if user and user['role'] == 'SU' else 'hidden')
        self.render_home()
        self.search()
        self.render_cart()
        self.render_account()

# The following are for tabs, their content, and interaction with the service layer
    def render_home(self):
        frame = self.frames['Home']
        # Keep the reader's scroll position when background work refreshes the UI.
        if getattr(self, 'home_canvas', None) is not None:
            if self.home_canvas.winfo_exists():
                self._home_scroll_position = self.home_canvas.yview()[0]
        self.clear(frame)
        self._home_images = []

        container = ttk.Frame(frame)
        container.pack(fill='both', expand=True)
        canvas = tk.Canvas(container, background=self.colors['background'],
                           highlightthickness=0, yscrollincrement=18)
        scrollbar = ttk.Scrollbar(container, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y', padx=(10, 0))
        canvas.pack(side='left', fill='both', expand=True)
        self.home_canvas = canvas
        content = ttk.Frame(canvas)
        window_id = canvas.create_window((0, 0), window=content, anchor='nw')
        content.bind('<Configure>', lambda event: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda event: canvas.itemconfigure(window_id, width=event.width))

        hero = ttk.Frame(content, style='Hero.TFrame', padding=(24, 18))
        hero.pack(fill='x', pady=(0, 22))
        hero.columnconfigure(0, weight=1)
        copy = ttk.Frame(hero, style='Hero.TFrame')
        copy.grid(row=0, column=0, sticky='nw')
        ttk.Label(copy, text='WELCOME TO YOUR READING ROOM',
                  style='Eyebrow.TLabel').pack(anchor='w')
        ttk.Label(copy, text='A story for every season.',
                  style='Hero.TLabel').pack(anchor='w', pady=(8, 4))
        subtitle = ttk.Label(copy, style='HeroBody.TLabel',
            text='Slow down. Find a new favorite. Stay for another chapter.', wraplength=470)
        subtitle.pack(anchor='w', pady=(0, 12))
        ttk.Button(copy, text='Browse the shelves',
                   command=lambda: self.tabs.select(self.frames['Catalog'])).pack(anchor='w')
        art = tk.Canvas(hero, width=292, height=143, background=self.colors['sage'],
                        highlightthickness=0, takefocus=0)
        art.grid(row=0, column=1, padx=(14, 0))
        self._draw_reading_nook(art)
        def fit_banner(event):
            if event.width < 940:
                art.grid_remove()
            else:
                art.grid()
            subtitle.configure(wraplength=max(250, event.width - (390 if event.width >= 940 else 70)))
        content.bind('<Configure>', fit_banner, add='+')

        section = ttk.Frame(content)
        section.pack(fill='x', pady=(0, 10))
        ttk.Label(section, text='Your next chapter', style='Section.TLabel').pack(side='left')
        ttk.Label(section, text='A few books to get lost in', style='Muted.TLabel').pack(side='right')
        snapshot = self.svc.store.snapshot()
        self.home_buttons = []
        recommendations = self.svc.recommendations()
        if not recommendations:
            ttk.Label(content, text='Your next discovery is waiting in the Catalog.',
                      style='Muted.TLabel', padding=20).pack(anchor='w')
        for index, (book, reason) in enumerate(recommendations):
            border = tk.Frame(content, background=self.colors['line'], padx=1, pady=1)
            border.pack(fill='x', pady=(0, 12))
            card = ttk.Frame(border, style='Paper.TFrame', padding=16)
            card.pack(fill='both', expand=True)
            card.columnconfigure(1, weight=1)
            cover = self._book_cover(card, book, index)
            cover.grid(row=0, column=0, rowspan=4, sticky='nw', padx=(0, 20))
            ttk.Label(card, text=book['category'].upper(),
                      style='Category.TLabel').grid(row=0, column=1, sticky='w')
            title = ttk.Label(card, text=book['title'], style='Book.TLabel', wraplength=500)
            title.grid(row=1, column=1, sticky='w', pady=(5, 3))
            rating, count = self.svc.rating(snapshot, book['id'])
            rating_text = f'{rating:.1f}/5 · {count} reviews' if count else 'No reviews yet'
            ttk.Label(card, text=f"{book['author']}  ·  {rating_text}",
                      style='PaperMuted.TLabel').grid(row=2, column=1, sticky='w')
            reason_label = ttk.Label(card, text=reason, style='PaperMuted.TLabel', wraplength=500)
            reason_label.grid(row=3, column=1, sticky='w', pady=(8, 0))
            ttk.Label(card, text=self.svc.dollars(book['price']), style='Price.TLabel').grid(
                row=0, column=2, rowspan=2, sticky='ne', padx=(14, 0))
            button = ttk.Button(card, text='Explore book',
                command=self.guard(lambda bid=book['id']: self.detail(bid)))
            button.grid(row=2, column=2, rowspan=2, sticky='se', padx=(14, 0), pady=(6, 0))
            self.home_buttons.append(button)
            def resize_text(event, label=title, reason_widget=reason_label):
                width = max(160, event.width - 310)
                label.configure(wraplength=width)
                reason_widget.configure(wraplength=width)
            card.bind('<Configure>', resize_text)

        def wheel(event):
            if getattr(event, 'num', None) == 4:
                step = -3
            elif getattr(event, 'num', None) == 5:
                step = 3
            else:
                step = -1 if event.delta > 0 else 1 if event.delta < 0 else 0
            if canvas.bbox('all') and canvas.bbox('all')[3] > canvas.winfo_height():
                canvas.yview_scroll(step, 'units')
            return 'break'
       # Local bindings only: other tabs and dialogs keep their normal scrolling.
        def bind_wheel(widget):
            widget.bind('<MouseWheel>', wheel, add='+')
            widget.bind('<Button-4>', wheel, add='+')
            widget.bind('<Button-5>', wheel, add='+')
            for child in widget.winfo_children():
                bind_wheel(child)
        bind_wheel(content)
        canvas.bind('<MouseWheel>', wheel)
        canvas.bind('<Button-4>', wheel)
        canvas.bind('<Button-5>', wheel)
        canvas.bind('<Down>', lambda event: canvas.yview_scroll(1, 'units'))
        canvas.bind('<Up>', lambda event: canvas.yview_scroll(-1, 'units'))
        canvas.configure(takefocus=1)
        canvas.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox('all'))
        canvas.yview_moveto(self._home_scroll_position)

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
        ttk.Combobox(frame, textvariable=self.sort, values=['title', 'price', 'rating', 'popularity', 'new arrivals'], state='readonly').pack(anchor='w', pady=8)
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
        for bid in selected:
            self.add_cart(bid)
        self.status.set(f'Added {len(selected)} book(s) to cart.')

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
        self.book_tree.delete(*self.book_tree.get_children())
        for b in books:
            self.book_tree.insert('', 'end', iid=b['id'], values=(b['title'], b['author'], b['category'], b['year'], self.svc.dollars(b['price']), f"{b['rating']:.1f} ({b['rating_count']})", 'Unavailable' if b['order_list'] == 'no-order' else 'Available'))
        self.catalog_info.configure(text=f'{count} books • Page {self.page+1}' + (' • Perceptual cover search: nearest results' if self.picture else ''))

    def open_selected(self):
        selected = self.book_tree.selection()
        if selected:
            self.detail(selected[0])

# Detail Window
# Ask-the-Book feature contains a spoiler shield
    def detail(self, bid):
        book = self.svc.view(bid)
        window = tk.Toplevel(self)
        window.title(book['title'])
        window.geometry('800x740')
        tabs = ttk.Notebook(window)
        tabs.pack(fill='both', expand=True, padx=12, pady=12)
        info = ttk.Frame(tabs, padding=12)
        tabs.add(info, text='Book & reviews')
        ttk.Label(info, text=book['title'], font=('TkDefaultFont', 20, 'bold'), wraplength=700).pack(anchor='w')
        ttk.Label(info, text=f"{book['author']} • {book['category']} • {book['year']} • {self.svc.dollars(book['price'])}").pack(anchor='w', pady=8)
        if book.get('cover'):
            try:
                from PIL import Image, ImageTk
                with Image.open(self.svc.store.root / book['cover']) as image:
                    image.thumbnail((100, 140))
                    photo = ImageTk.PhotoImage(image)
                label = ttk.Label(info, image=photo)
                label.image = photo
                label.pack(anchor='w')
            except (ImportError, OSError):
                pass
        ttk.Label(info, text=book['description'], wraplength=700).pack(anchor='w', pady=8)
        ttk.Label(info, text=f"Rating: {book['rating']:.1f}/5 • {book['rating_count']} reviews • {book['order_list'] or 'Available'}").pack(anchor='w')
        buy = ttk.Button(info, text='Add to cart', command=self.guard(lambda: self.add_cart(bid)))
        buy.pack(anchor='w', pady=8)
        if book['order_list'] == 'no-order':
            buy.state(['disabled'])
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
            ttk.Label(ask, text='Spoiler Shield • Set the last chapter you have finished.').pack(anchor='w')
            progress = tk.IntVar(value=self.ai.progress(bid))
            tk.Scale(ask, variable=progress, from_=0, to=len(book['chapters']), orient='horizontal', resolution=1).pack(fill='x')
            question = tk.StringVar()
            ttk.Entry(ask, textvariable=question).pack(fill='x', pady=8)
            answer = tk.Text(ask, wrap='word', height=15, state='disabled')
            answer.pack(fill='both', expand=True)
            
                 
            def send():
                q, n = question.get(), progress.get()
                self.worker(lambda: self.ai.ask_book(bid, n, q), lambda text: self.write(answer, text))
            ttk.Button(ask, text='Ask about completed chapters', command=self.guard(send)).pack(anchor='e', pady=5)
            actions = ttk.Frame(ask)
            actions.pack(fill='x')
            for label, prompt in [('Recap', 'Recap so far'), ("Who's who", 'Describe the characters introduced so far'), ('Quiz me', 'Create 5 questions using only the supplied passages'), ('Explain passage', 'Explain this passage from completed chapters: ')]:
                ttk.Button(actions, text=label, command=lambda p=prompt: question.set(p)).pack(side='left', padx=3)
            ttk.Button(ask, text='Read answer aloud', command=self.guard(lambda: self.read_aloud(answer.get('1.0', 'end')))).pack(anchor='w', pady=5)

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
        self.worker(lambda: subprocess.Popen([binary, '--stdin'], stdin=subprocess.PIPE).communicate(text.encode()))

# Cart and Checkout tab
    def add_cart(self, bid):
        self.svc._actor(self.svc.store.snapshot(), {'RC', 'VC'})
        if bid not in self.cart:
            self.cart.append(bid)
        self.render_cart()
        self.status.set('Added to cart.')

    def render_cart(self):
        frame = self.frames['Cart']
        self.clear(frame)
        ttk.Label(frame, text='Your cart', font=('TkDefaultFont', 20, 'bold')).pack(anchor='w')
        lookup = {b['id']: b for b in self.svc.store.snapshot()['books']}
        subtotal = 0
        for bid in self.cart:
            book = lookup[bid]
            subtotal += book['price']
            row = ttk.Frame(frame)
            row.pack(fill='x', pady=6)
            ttk.Label(row, text=f"{book['title']} • {self.svc.dollars(book['price'])}").pack(side='left')
            ttk.Button(row, text='Remove', command=self.guard(lambda b=bid: self.remove_cart(b))).pack(side='right')
        user = self.svc.me()
        total = int((Decimal(subtotal) * Decimal('.9')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) if user and user['role'] == 'VC' else subtotal
        ttk.Label(frame, text=f'Subtotal: {self.svc.dollars(subtotal)} • Total: {self.svc.dollars(total)}').pack(anchor='w', pady=12)
        ttk.Label(frame, text='An unaffordable checkout deducts a $1 fine. A negative balance suspends the account.').pack(anchor='w')
        ttk.Button(frame, text='Confirm purchase', command=self.guard(self.checkout)).pack(anchor='w', pady=12)

    def remove_cart(self, bid):
        self.cart.remove(bid)
        self.render_cart()

    def checkout(self):
        result = self.svc.checkout(self.cart)
        if result['ok'] or not self.svc.me():
            self.cart.clear()
        messagebox.showinfo('Checkout', result['message'], parent=self)
        self.refresh()

# Account tab [customer only] - balance, library, ledger
    def render_account(self):
        frame = self.frames['My Account']
        self.clear(frame)
        user = self.svc.me()
        if not user or user['role'] not in ('RC', 'VC'):
            ttk.Label(frame, text='Log in as a customer to manage your balance and library.').pack(anchor='w')
            return
        data = self.svc.account()
        ttk.Label(frame, text=f"{user['name']} • {self.svc.dollars(user['balance'])} • {user['role']}", font=('TkDefaultFont', 20, 'bold')).pack(anchor='w')
        ttk.Label(frame, text=f"Warnings: {user['warnings']} • Books purchased: {user['purchases']} • Spent: {self.svc.dollars(user['spent'])}\nVIP: more than 3 books purchased OR more than $200 spent.").pack(anchor='w', pady=8)
        def deposit():
            value = simpledialog.askstring('Deposit', 'Simulated deposit, $1–$1,000:', parent=self)
            if value:
                self.svc.deposit(value)
                self.refresh()
        ttk.Button(frame, text='Deposit funds', command=self.guard(deposit)).pack(anchor='w')
        ttk.Label(frame, text='My Library', font=('TkDefaultFont', 14, 'bold')).pack(anchor='w', pady=10)
        for book in data['library']:
            ttk.Button(frame, text=book['title'], command=self.guard(lambda bid=book['id']: self.detail(bid))).pack(anchor='w')
        history = self.tree(frame, ('Date', 'Event', 'Amount', 'Balance'))
        for row in reversed(data['ledger']):
            history.insert('', 'end', values=(row['time'][:19], row['kind'], self.svc.dollars(row['delta']), self.svc.dollars(row['balance'])))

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
        self.chat_question.set('')
        self.write(self.chat_output, 'You: ' + question)
        self.worker(lambda: self.ai.chat(question), lambda answer: self.write(self.chat_output, answer))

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
        fields = [(k, k.replace('_', ' ').title(), str(book.get(k, '')) if k != 'price' else str(book.get(k, 0)/100)) for k in keys]
        fields += [('cover', 'Cover image path (optional)', ''), ('figures', 'Figure image paths, separated by ;', ''), ('full_text', 'UTF-8 full text path (optional)', '')]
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
            report = self.svc.report(period)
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
        variables, result = {}, {}
        for i, (key, label, default) in enumerate(fields):
            ttk.Label(window, text=label).grid(row=i, column=0, sticky='w', padx=12, pady=6)
            var = tk.StringVar(value=default)
            variables[key] = var
            ttk.Entry(window, textvariable=var, width=48).grid(row=i, column=1, padx=12)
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
        window.grab_set()
        self.wait_window(window)
        return result