"""The phone's own functions: calls, texts, contacts, and what rings.

    service     the resident part, org.kiteos.Calls1 and org.kiteos.Contacts1
    client      how the screens, the shell and the lock screen talk to it
    store       calls and texts (SQLite); contacts: people (vCards in SQLite)
    phoneapp, messages, contactsui, callscreens     what is seen

docs/MOBILE-CALLS.md says how it fits together. Numbers, names and words of
texts never go to a log."""
