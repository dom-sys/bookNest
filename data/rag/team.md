# BookNest team guide

This file is local knowledge for the BookNest chat assistant (retrieval-augmented generation, RAG). It describes the team that built BookNest and who is responsible for each part of the system.

## Team overview

BookNest was built by a team of five students at the City College of New York (CCNY) as an AI-enabled multimodal smart bookstore. The system is divided into five subsystems, and each team member owns one:

- Domenica Herrera — User Management & Authentication
- Wendy Gutierrez — Store Management
- Yasmin Guerra Flores — Frontend UI
- Nathan Chen — Reviews, Warnings & Conduct
- Rawnak Ahmed — AI Feature & Creative Feature (including Ask-the-Book)

All subsystems share the same local data files through one central storage layer. The team documented the design in the BookNest Software Requirements Specification, Version 2.0, and keeps the code in a shared GitHub repository.

## Domenica Herrera — User Management & Authentication

Domenica Herrera is responsible for how people join and sign in to BookNest. This subsystem covers account registration (username, display name, opening deposit, and face enrollment), face-based login with the webcam, the 60-second pause after three failed login attempts, automatic logout after 15 minutes of inactivity, and the super-user's recovery passphrase. It also lets the super-user reopen suspended accounts, delete face samples, and re-enroll faces or retrain the face model.

## Wendy Gutierrez — Store Management

Wendy Gutierrez is responsible for the bookstore itself. This subsystem covers the catalog, browsing and filtering, keyword and picture search, the three Home page recommendations, the shopping cart and checkout, prepaid balances and deposits, the $1 fine for unaffordable purchases, VIP promotion and the 10% VIP discount, transaction history, adding and editing books, and the super-user's financial reports.

## Yasmin Guerra Flores — Frontend UI

Yasmin Guerra Flores is responsible for the BookNest desktop interface built with Tkinter. This subsystem covers the window layout and navigation between the Home, Catalog, Cart, My Account, Assistant, and SU Console tabs; book pages, forms, and dialogs; adjustable text size and keyboard-accessible controls; and running slow work such as camera capture and AI answers in the background so the window stays responsive.

## Nathan Chen — Reviews, Warnings & Conduct

Nathan Chen is responsible for ratings, reviews, and community conduct. This subsystem covers 1–5 star ratings and comments, double weight for verified purchasers, the to-order and no-order lists, the super-user's taboo-word list, masking taboo words with asterisks, blocking comments with more than 3 taboo words, issuing warnings, demoting VIP customers, and suspending registered customers who collect too many warnings.

## Rawnak Ahmed — AI Feature & Creative Feature

Rawnak Ahmed built BookNest's intelligent features: the chat assistant and the Ask-the-Book reading companion. This subsystem covers the chat assistant — which answers from local store and team files (RAG), from the local Ollama model (LLM), or from authorized account and financial lookups, and labels every answer with its source — and the creative feature, Ask-the-Book: a spoiler-safe reading companion that answers questions using only the chapters a reader has finished, cites chapter and paragraph, and offers recaps, character lists, quizzes, and read-aloud.

## What these files contain

The BookNest RAG files (store.md and team.md) contain only general information about the store and the team's roles. They contain no personal credentials or passwords, no biometric samples or face images, and no financial records, balances, or customer data. Account and financial questions are answered from the store's protected records, and only for users who are allowed to see them.
