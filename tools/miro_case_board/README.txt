MIRO CASE BOARD  -  READY LAND BUYERS
=====================================
What it does
  You pick a lead folder (the one with the PDFs, LEAD_SUMMARY.md, CONTACTS.csv).
  It draws that deal as one frame on your Miro board: subject/parcel card, heir
  family tree (signed / unsigned / missing, missing = red circle), chain-of-title
  timeline, liens column, contacts, every document pinned as a card with its local
  file path and wired to the right person, an 8-point red-flag checklist and an
  offer/deal box. Then it writes the frame link into MASTER_LEADS.xlsx
  (column "miro_board") and drops "MIRO CASE BOARD.url" in the lead folder.
  Run it again any time: the SAME frame is updated, never duplicated. Anything you
  edit on the board is never overwritten.

HOW TO GET YOUR MIRO TOKEN (about 3 minutes, one time)
  1. Go to https://miro.com/app/settings/user-profile/apps  (Miro > profile >
     Settings > "Your apps").
  2. Click "Create new app".  Name it  READYLAND Case Board.
     (If Miro asks for a team, pick the team that owns your board.)
  3. Under Permissions tick BOTH:  boards:read   and   boards:write
  4. Click "Install app and get OAuth token". Choose the team that has the board,
     then Add. Miro shows an Access token. Copy it.
  5. Open "MIRO CASE BOARD.bat" -> menu 5 (Settings) -> 2 -> paste the token
     (nothing shows while you paste, that is normal) -> Enter.
  6. Menu 5 -> 1 -> paste the URL of the board you want the case files on
     (recommended: a NEW board named "READYLAND CASE FILES"; your big strategy board
     has 3,000+ items and would get crowded). Then menu 4 = Test the connection.
  The token lives only in miro_config.json in this folder. Never share that file.
  If Miro says the token expired, repeat step 4 and paste it again.

RUN IT
  Double-click "MIRO CASE BOARD.bat"      -> menu (1 = pick a lead from the list)
  Drag a lead folder onto the .bat         -> builds that one
  MIRO CASE BOARD.bat "<folder>" --dry-run -> draws preview\<name>.svg, no Miro, no token
  MIRO CASE BOARD.bat --update-all         -> re-sync every board built before
  Menu R / --restore                       -> bring back cards you deleted on the board

EDITING ON THE BOARD
  * Person cards and flag cards have a line  STATUS: ...  Change the word and run
    the tool again: SIGNED = green, UNSIGNED = yellow, MISSING = red + red circle,
    DECEASED = grey.   Flags/liens: CLEAR = green, CHECK = yellow, FLAG = red.
  * "??" means "fill me in". Type over it on the board.
  * Want facts the folder does not have (parcel, heirs, liens, timeline, offer)?
    Put a file CASE_BOARD.json in the lead folder - see HANDOFF.md for the format.

If something goes wrong: logs\case_board_YYYYMMDD.log (the token is never logged).
