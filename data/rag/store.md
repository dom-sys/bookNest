# BookNest store guide

This file is local knowledge for the BookNest chat assistant (retrieval-augmented generation, RAG). Each section answers one kind of question about the store. The rules here match the running application (SRS Version 2.0 and the project specification).

## About BookNest

BookNest is an AI-enabled, multimodal smart bookstore. It is a local desktop application written in Python with a Tkinter interface. It runs entirely on one computer: there is no website and no database server. All store data lives in local JSONL and text files. Customers pay with simulated prepaid balances; no real money or payment cards are involved.

BookNest offers book browsing and search (by keyword or by picture), personal recommendations, a shopping cart with VIP discounts, ratings and reviews with taboo-word moderation, face-based login, a chat assistant, and a creative reading companion called Ask-the-Book.

## System architecture

BookNest has four layers:

- Presentation layer: a Tkinter desktop interface with Home, Catalog, Cart, My Account, Assistant, and SU Console tabs. Slow work (camera capture, model training, AI answers) runs in background threads so the window stays responsive.
- Service layer: Python modules that enforce the business rules — authentication, purchases, discounts, fines, moderation, and role-based access. The interface only shows controls; the service layer decides what each user may do.
- AI/ML layer: local face recognition, picture search by perceptual image hashing, recommendations, the chat assistant, and Ask-the-Book. Text generation uses an optional local Ollama model (llama3.2:3b) reached only at the loopback address 127.0.0.1, so no data leaves the computer.
- Persistence layer: local JSONL files for users, books, orders, the ledger, reviews, views, moderation events, chat history, reading progress, and question usage. A write-ahead journal makes every change atomic and recovers cleanly after a crash.

## User roles and permissions

BookNest has four kinds of users.

- Visitor (VS): anyone who has not logged in. Visitors can browse and search the catalog, open book pages, rate and review books (one review per book per session), use the chat assistant with limited answers, and preview Ask-the-Book on chapter 1 only (3 questions per session). Visitors cannot buy books.
- Registered customer (RC): a customer who joined with an opening deposit and face enrollment. Registered customers can deposit money, buy books, keep a library, see their own balance and transaction history, and use Ask-the-Book on books they own (20 questions per day).
- VIP customer (VC): a registered customer promoted for loyal buying. VIP customers get 10% off every purchase, unlimited Ask-the-Book questions on books they own, and fuller chat answers.
- Super-user (SU): the store administrator. The super-user adds, edits, and deactivates books, overrides order lists, maintains the taboo-word list, reopens suspended accounts, manages face samples, and views financial and moderation reports. Only the super-user can ask the assistant about store finances. The super-user does not buy books.

Chat answers grow with the role: visitors receive the shortest answers from the fewest sources, then registered customers, then VIP customers, and the super-user receives the most.

## Registration and login

To join, a visitor chooses a username (3–32 letters, numbers, underscores, or hyphens; not already taken), a display name, and an opening deposit above $0 and at most $1,000, then completes face enrollment with the webcam. Face samples stay on the local computer.

Registered customers, VIP customers, and the super-user log in with their face. After three failed login attempts, login is paused for 60 seconds. A session ends automatically after 15 minutes of inactivity. The super-user also has a recovery passphrase (at least 12 characters, stored only as a salted hash) for when face login is unavailable. Suspended accounts cannot log in.

## Balances, deposits, fines, and suspension

Customers keep a prepaid balance in their account. A single deposit must be between $1 and $1,000.

At checkout, the total (after any VIP discount) is compared with the balance:

- If the balance covers the total, the purchase completes, the money is deducted, and the books join the customer's library.
- If the customer cannot afford the cart (the total is more than the balance), the purchase does not happen and a $1 fine is charged instead.
- If a fine makes the balance negative, the account is suspended immediately and the customer is logged out.

A suspended customer cannot log in and must ask the super-user to reopen the account. The super-user reopens it by depositing enough money to make the balance positive; the account then returns as an active registered customer. If the suspension was caused by warnings, the warnings are reset to zero.

Carts that are empty, contain a book the customer already owns, or contain a book on the no-order list are rejected without any fine.

## VIP promotion and discount

A registered customer is promoted to VIP customer after a successful purchase when either condition is true:

- they have purchased more than 3 books in total (that is, 4 or more), or
- they have spent more than $200 in total (amounts actually paid, after discounts).

Promotion is checked after each purchase. A customer with 3 or more warnings is not promoted. VIP customers receive a 10% discount on every purchase, rounded to the nearest cent.

## Browsing, search, and recommendations

The catalog lists active books 20 per page. Customers can filter by category, author, and publication year, and sort by title, price, rating, popularity, or newest arrivals.

Keyword search matches words in the title, author, description, and tags, and tolerates small spelling mistakes.

Picture search: a user can attach an image of a book cover or of an internal figure (an illustration inside the book). BookNest compares it with every stored cover and figure using a perceptual image fingerprint, so a resized or slightly different copy still matches. Close matches are shown first. When keywords and a picture are both given, the two rankings are combined.

The Home page shows three recommended books:

- Registered and VIP customers with history get personal picks based on the books they viewed and bought (purchases count three times as much as views), comparing category, author, and description.
- Visitors, the super-user, and customers without history see the three most purchased and browsed books ("Popular now").

Recommendations never include books the customer already owns or books on the no-order list.

## Ratings, reviews, and order lists

Any user can rate a book from 1 to 5 stars and leave a comment of up to 500 characters. Reviews from customers who purchased the book are verified and count twice as much in the book's weighted average rating.

Order lists are based on the weighted rating:

- No-order list: a book with more than 3 ratings and an average below 2. It cannot be purchased and is not recommended.
- To-order list: a book with more than 3 ratings and an average above 4. These are popular books the store should restock.

The super-user can override a book's list by hand.

## Taboo words, warnings, demotion, and suspension

The super-user maintains a list of taboo words. When a comment is posted, each taboo word is replaced with asterisks (*) of the same length. Matching also catches common disguises such as capital letters, repeated letters, and number or symbol swaps (0 for o, 1 for i, 3 for e, 4 or @ for a, $ for s).

- A comment with up to 3 taboo words is posted with those words masked.
- A comment with more than 3 taboo words is blocked entirely, and its author receives 1 warning.

Consequences of warnings:

- A registered customer with more than 2 warnings (3 or more) is suspended and logged out.
- A VIP customer who reaches 3 warnings is demoted to registered customer; another blocked comment then suspends the account.
- Blocked comments from visitors are recorded for the super-user to review.

## How the chat assistant answers

The Assistant tab answers questions about the store, books, and your own account. Every answer is labeled with how it was produced:

- Financial and administrative questions (such as revenue, sales reports, deposits, or the ledger) are answered only for the super-user, with a report computed directly from the store records. Other users are told the information is restricted.
- Questions about your own account (balance, orders, purchases, library) are answered for logged-in customers directly from their own records. Visitors are asked to log in.
- Other questions are first checked against local files: this store guide, the team guide, and the book catalog. If a relevant passage is found, the answer is labeled RAG and lists its sources; the local Ollama model writes the answer using only those passages, or the passages themselves are shown ("RAG-only mode") when Ollama is not running.
- If nothing in the local files is relevant, the question is passed to the local Ollama model and labeled LLM. If Ollama is not running, the assistant says the model is unavailable.

Private account details, financial records, and face images are never sent to the language model.

## Ask-the-Book (creative feature)

Ask-the-Book is BookNest's reading companion. A reader sets the last chapter they finished and asks questions about the book. Answers use only the chapters already read and cite them by chapter and paragraph — later chapters are filtered out before any search, so they can never leak into an answer (the Spoiler Shield). Quick actions offer a recap, a who's-who of characters, a quiz, and passage explanations, and answers can be read aloud.

Access: visitors can preview chapter 1 (3 questions per session); registered customers can ask about books they own (20 questions per day); VIP customers and the super-user have no daily limit.

## Store data and privacy

BookNest stores everything locally on the store's computer: account records, the catalog, orders, the ledger, reviews, chat history, and reading progress in JSONL files, and face samples in a local biometrics folder. Face images never leave the computer and are never given to the language model. The super-user's recovery passphrase is stored only as a salted hash.
