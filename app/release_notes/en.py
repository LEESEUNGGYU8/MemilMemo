"""Release notes (English). Translated from ``ko.py``. Format: see ``__init__.py``."""

TEXT = """
## 1.4.0
### AI agents
- Turn on Settings > AI agent and AI agents can read, create, and change your notes.
- Agents that run commands connect with the memil command, and AI apps that support MCP connect with the MCP settings.
- You can register MemilMemo's instructions with Claude Code, Codex, and others automatically.
- You can save a Claude Desktop extension file to connect MemilMemo.
- You can set what AI agents may do and enter working instructions for them.
- Changes made by an AI agent are marked "AI" in the edit history.
- You can be notified when your AI agent changes a note.
### Convenience
- "To-dos" in the main window gathers the open to-dos of all your notes so you can check them off in one place.
- Files kept in a note can also be opened on the other PCs (up to 200 MB).
- You can set "Always on top" for each note.
- You can delete all checked items at once from the More menu of a note.
- You can choose whether others are notified when you create or edit a note.
- Entering an email address as a link opens a new message in your mail app.
### Changes
- "Private" notes now appear only on PCs you have allowed, even if the names are the same.
- Strengthened the safety checks for opening files and links received from other PCs.
- Confirmation and notice windows now look like the other windows.
- The order of "Done" and "Cancel" in widget settings now matches the other windows.
### Fixes
- Fixed the app still showing as connected after the connection to the sharing PC was lost because of sleep or an unplugged network cable.
- Fixed changes that could be lost if you quit the app while disconnected right after saving text or adding a widget.
- Fixed text that could be lost if another PC changed the note's folder or visibility while the text was being saved.
- Fixed widgets becoming unusable if the connection was lost right after they were added.
- Fixed actions in a widget not being applied if the connection was lost right after them.
- Fixed notes staying "being edited" on other PCs after an earlier version was restored on the sharing PC.
- Fixed D-day, the calendar, and dates in the list staying on the previous day when the date changed while the app was running.
- Fixed old formatting that could remain when a formatted note was changed to plain text on another PC.
- Fixed the space above and below a widget changing when its note was edited.
- Fixed slow display and typing in notes with long text that has no spaces.
- Fixed long text in alert cards being cut off at the top and bottom.
- Fixed the "Attach as" button covering the name of a file attached as a link.
- Fixed a possible crash when all text was deleted on another PC from a note showing the "Attach as" button.
- Fixed some features that could stop working from time to time while sharing notes (Store version only).

## 1.3.0
### Videos, slides, and tables
- You can add a video to a note and play it inside the note or in full screen.
- PowerPoint and PDF files can be paged through inside a note or shown as a full-screen slide show (PowerPoint files can be added on PCs with PowerPoint installed).
- Videos and slides you add also appear on the other PCs and can be saved as the original file (version 1.3.0 or later).
- A range of cells copied from Excel is pasted into a note as a table, with merged cells, alignment, and bold text kept.
- You can change how a file is attached from the bar at the top of a video or slides, or from the right-click menu of a file link.
### Convenience
- You can search the text of a note with Ctrl+F. Notes opened from the list's search results show where the search term appears.
- Added "Duplicate" to the note menu and the list menu.
- You can hide all notes for now and show them again from the tray menu or with a shortcut.
- Dragging a note from the list onto a folder on the left moves it to that folder.
- You can sort the list by edited time, created time, or title.
- Added search to the Edit history window.
- Added "Find notes" and "New note from clipboard" to the taskbar icon's right-click list (except in the Store version).
- Added "Check for updates" to Settings > About. The app now also checks for a new version once a day while it is running (except in the Store version).
- Added "Rate app" to Settings > About (Store version only).
### Data protection
- The first time the app runs after an update, a copy of your note data is saved and checked against the original before the update is applied.
- Automatic backups now include the video and slide files in your notes.
### Interface
- Notes folded into icons now look like a sheet of notepaper.
- Reduced the installed size from 180 MB to 126 MB.
- Mention alerts stay on the screen until you close them.
- Hovering over the user icon in the title bar shows your name and whether you are online.
- Made the transparency slider in the note menu narrower.
- Pressing Esc in the main window's search box clears the search term.
- In the grid view, the arrow keys move to the note above, below, left, or right.
- For text you can select with the mouse, such as addresses, "Copy" in the right-click menu copies all of it when nothing is selected.
- Corrected typos and made the wording more consistent.
### Fixes
- Fixed alerts not appearing for people who were mentioned, or mentioned again, in a note.
- Fixed alerts showing "(empty note)" instead of the title for notes whose first line is blank.
- Fixed Settings and Edit history being impossible to open when the main window is narrow.
- Fixed drop-down lists flickering and showing what is behind them while opening.
- Fixed the wrong menu opening when you pressed the Menu key in a note or right-clicked a preview, a number box, or a scroll bar.
- Fixed the outer menu staying open after an item in a submenu was chosen.
- Fixed widgets changing size only after the mouse stopped while dragging to resize them.
- Fixed changes to how a file is attached not being saved for files dropped from File Explorer.
- Fixed the selected entry being cleared when the Edit history list was refreshed.
- Fixed a blue outline appearing around the user icon in the title bar.

## 1.2.0
### Languages
- Added Simplified Chinese, Traditional Chinese, and Spanish.
- Added holidays for mainland China, Taiwan, Hong Kong, Spain, and Mexico to the Calendar widget. New calendars automatically use the country from your Windows region settings.
- You can now set a reminder right from Chinese and Spanish dates in the note text.
- In English and Spanish notes, a day written without a month is now recognized as a date.
- Phone numbers with a country code and phone numbers from the countries of the display language can now be copied too.
### Search and sorting
- You can use * and ? as wildcards in search terms.
- Typing only Korean consonants searches titles, folders, tags, and @names by their initial consonants (not note text).
- If Korean typed with the keyboard in English mode finds nothing, the search is retried in Hangul.
- With the Chinese display language, you can search titles, folders, tags, and @names by the first letters of their pinyin.
- Folders, tags, and names are sorted in the dictionary order of the display language, and numbers in names are compared by value.
### Import from Sticky Notes
- In Settings > Import, you can bring in Windows Sticky Notes along with their formatting, images, and positions.
- Sticky Notes files from Windows 7 and 8 also appear in the list automatically.
- Turning on "Also find deleted notes (beta)" recovers notes deleted in Sticky Notes that still remain in its file.
### Interface
- Added "Release notes" to Settings > About.
- The status line at the bottom of the main window now appears over the list instead of pushing it up.
- Renamed "Folding" in Settings to "Fold and dock". "Show animations" and "Animation speed" moved to General, and "Mini games in notes" moved to Notes.
- Unified the look of scroll bars, lists, and checkboxes, which used to differ between windows.
- Made the wording throughout the app shorter and more consistent.
### Fixes
- Fixed the top of the bell badge being cut off on icons of notes with reminders.
- Fixed long widget names being cut off in the list for adding widgets.

## 1.1.0
### Main window
- Redesigned the main window. You can view notes in the sidebar by All, Shown, Hidden, Reminders, folder, or tag, and display them as a list or grid in three sizes.
- Clicking a note in the list brings it to the front, and a second click puts it back where it was.
- Changed the title bar of every window to match the app's design.
### Reminders
- Added note reminders. You can set repeats and early reminders and choose whether each one goes to everyone, only you, or selected participants.
- Added "Schedule unchecking", which clears all to-do checkboxes at regular intervals.
### Sharing
- Notes made into notices stay pinned at the top of the list, and you can see who has read them.
- When you type @name in a note, that person gets a notification.
### Writing notes
- Added Poll, Order list, Ladder game, D-day, Calendar, Chart, and Gomoku widgets, along with tables.
- You can set a reminder right from a date in the note text and copy phone numbers and email addresses, while #tags are collected in the sidebar.
- Selecting numbers shows their sum and average, and pressing Tab on a line ending in "=" fills in the calculated result.
- You can choose how files are added to a note.
- You can set transparency and word wrap for each note and shrink notes to a smaller size than before. Double-clicking the resize handle fits the note's height to its content.
### Convenience
- Added shortcuts that work anywhere, along with a find window. Ctrl+Alt+N creates a new note, Ctrl+Alt+F finds notes, and you can also assign mouse buttons.
- You can create a new note from text or an image on the clipboard, and this option is also in the desktop and file right-click menus.
- Added printing and saving notes as PDF, with a print preview.
- As an experimental feature, you can attach a note to a program window so it moves along with that window.
### Performance and fixes
- Reduced memory usage, and the list and search are now faster even with many notes.
- Fixed dragging text within a note so it lands where you release the mouse.
- If the sharing PC runs 1.0.4 or earlier, shared reminders, notices, read receipts, @name mentions, and widgets are not available.

## 1.0.4
- If you choose "Use on this PC only" on first launch, notes are saved only on this PC and are not shared with other PCs.
- When you are using it alone, clicking "Start sharing" in Settings > Network turns this PC into the sharing PC.
- Added "Change connection" to Settings > Network.
- Lists can now be nested across multiple levels. Press Tab to indent a line one level, or Shift+Tab to bring it back out.
- Bullets in square lists change with each level, in the order ■ ○ – ·.
- Added numbered lists, which renumber themselves when lines are added or removed partway through.
- Typing -, 1., or [] followed by a space at the start of a line turns it into a list, and pressing Backspace right away brings back the original characters.
- Web addresses and file: addresses become links when you type or paste them.
- Completed to-dos are shown in faded text with a strikethrough.
- Bullets and to-do boxes now match the text size and stay crisp at higher display scaling.
- Added spacing between lists, text, and images.
- Changed the default list bullet from a circle to a square.
- Pressing Backspace at the start of a list line moves it out one level, and at the first level the line stops being a list item.
- Added "Copy Formatting" and "Paste Formatting" to the right-click menu of the note text, so you can carry text styles and bullets over to other notes.
- Expanded the note colors from 8 to 16.
- Increased the text color swatches to 100, sorted by hue.
- Added "More colors" to text and note colors. You can choose any shade or enter a color code, and the ones you have used appear among recent colors.
- The text color button shows the color of the current text.
- Choosing "Default color" for text clears the assigned color, and the text then adjusts automatically to the note color.
- If text is invisible against a new note color, it automatically changes to a readable shade of the same hue.
- Notes folded into icons and note folders can now be selected with a click and opened with a double-click, just like desktop icons.
- You can hold Ctrl to add icons one at a time or use Shift to select a range.
- A selection box dragged from an empty spot on the desktop now includes note and folder icons too.
- You can select file icons and note icons on the desktop together and drag them all at once.
- Selected icons open with Enter and are removed with Delete, with files going to the Windows Recycle Bin and notes to the note Trash.
- Dropping selected icons onto the Windows Recycle Bin icon also deletes them.
- Double-clicking a note folder icon opens a folder window where you can view notes as icons, a list, or a grid.
- Moved "Show Notes on Desktop" to the folder icon's right-click menu.
- Dropping a note icon onto an open folder window moves the note into that folder.
- Added "Delete folder" to the right-click menu of note folder icons.
- Deleted notes can be restored from the Trash for 30 days, after which they are gone for good.
- The Trash can also be viewed as icons, a list, or a grid, and double-clicking an item shows its content, who deleted it and when, and the time remaining.
- Added "Delete" to the right-click menu of folded notes.
- Merged "Saved copies" in Settings into "Restore from backup", which joined PCs can now open as well.
- In "Restore from backup", you can choose a backup file directly or drag it onto the window.
- Joined PCs can also start sharing from a backup file.
- Added "Animation speed" to Settings, letting you set how fast notes fold and unfold, from 0.5x to 2x.
- Number fields in Settings and the connection window accept only digits and periods, with units shown outside the field.
- Private folders now show a lock in their own color in the folder list.
- Entries in the edit history are now titled like "Edited by Jiwoo".
- Centered the text in one-line message boxes vertically with the icon.
- In 1.0.3 and earlier, list levels look wider, all bullets are squares, and numbers show as plain text.
- If the sharing PC runs 1.0.3 or earlier, the Trash is not available.

## 1.0.3
- If you set a password when you start sharing, only PCs that know it can join.
- Version 1.0.2 and earlier cannot join a password-protected share.
- When joining, PCs that are sharing on the local network are listed automatically.
- If the sharing PC's address changes or another PC takes over sharing, the app reconnects automatically.
- Even while disconnected from the sharing PC, you can create new notes and edit notes you have received.
- Once reconnected, you can choose whether to upload the notes you wrote in the meantime as private notes, delete them, or hold them for later.
- A one-line notice above the list shows when you are viewing a copy.
- Notes that others created while you were not connected are added as hidden instead of piling up in one spot on the desktop.
- When uninstalling, you can choose whether to delete your note data as well.
- Notes folded into icons and note folders now line up on the same grid and at the same size as desktop icons.
- Changing the desktop icon size now automatically applies to note and folder icons too.
- Renamed "New Note" in the desktop right-click menu to "Add New Note" and introduced an "Add New Note Folder" item.
- You can rename note folder icons right in place.
- Dropping a note folded into an icon onto a folder icon moves it into that folder.
- Rounded the corners of the open folder icon.
- A note someone else is editing cannot be made private or moved to a private folder.
- Fixed an issue where adding a period or space to the end of a link name opened a program without asking for confirmation.
- Fixed part of a note's text disappearing on other PCs when the note contained the < > symbols.
- Fixed an issue where typing after leaving the cursor in a note for a long time overwrote changes others had made in the meantime.
- Fixed an issue where notes recovered on the sharing PC by undoing a delete or restoring from history showed up as an empty window and could not be edited.
- Fixed an issue where making a folder private reset the positions and folded state of the notes inside it.
- Fixed an issue where unsent text ended up in a different note or overwrote newer text when the connection dropped and came back.
- Fixed an issue where folding a note that had been on a disconnected monitor made it disappear off screen.
- Fixed an issue where launching the app while it was already running opened a second instance.
- Fixed an issue where changing the folded shape in Settings did not apply to notes that were already folded.
- Fixed an issue where the most recent text was not saved if the app was closed right after typing.
- Fixed an issue where the history of notes deleted from a private folder became visible to others after the folder was made public or removed.
- Fixed an issue where, when two PCs used the same nickname, turning one off interrupted editing on the other.
- Fixed an issue where changes from a PC that lost its connection while editing were not recorded in history.
- Fixed an issue where the sharing PC froze for a while when it received long text in a certain format.

## 1.0.2
- When someone edits a note, a notification appears in the lower-right corner of the screen, and you can turn this on or off in Settings > Notifications.
- You can view deleted notes in the history window and restore them as new notes.
- Clicking the count button on the note list cycles the list through All, Shown, and Hidden.
- Notes now remember separate positions for when they are folded and unfolded.
- You can drag a note to any of the four screen edges or to the border between monitors to dock it as a tab.
- When the right-click menu is turned on in Settings, you can create a new note with a link to any file or folder from that item's menu.
- Organized the Settings window into sections.
- Added a setting that automatically installs new versions at startup, which is off by default.
- After taking over sharing from a copy and then returning to the original sharing PC, you can bring in the notes written in the meantime from "Saved copies".
- Even when you switch between several sharing PCs, only one copy is kept for each sharing PC.
- Changed the app's name in the Japanese interface to メミメモ.
- Fixed an issue where updating from within the app hid one note from the desktop.
- Fixed an issue where a note that had been docked to an edge stayed on top of other windows after being unfolded.
- Fixed a translucent panel showing around folded icons and notifications.
- Fixed a small window that briefly appeared when opening Settings.
- Fixed the backup interval field in Settings being cut off.
- Fixed notes that had already been brought in from a copy showing up in the list again.
- Fixed message box text wrapping at awkward places.
- Fixed the taskbar showing the app's name as SyncNotes. On updated PCs, the change takes effect after you sign in to Windows again.
- Improved security when handling notes and links sent from other PCs.

## 1.0.1
- New note notifications now appear in the lower-right corner of the screen regardless of Windows notification settings.
- Notes someone else is editing cannot be deleted, and if you try, a window explains why.
- Fixed an issue where notes containing only an image were shown as "empty note".
- Rebuilt the note right-click menu and added options to copy and save images.
- Simplified the Participants window.
- When a note containing an image is folded, a small version of the image appears on its icon.
- If the sharing PC can no longer be used, another PC can take over sharing from Settings > Backup > "Saved copies".
- From "Saved copies", you can bring in notes that are missing on the sharing PC.
- Notes inside a private folder stay private even when the folder is deleted.
- Fixed "Undo" appearing on notes that had not been deleted.

## 1.0.0
- Renamed the app from SyncNotes to MemilMemo and gave it a new icon.
- When someone creates a new note or makes one public, a notification appears, and you can turn it off in Settings > Notes.
- In Settings, you can set the visibility of new notes to "Everyone" or "Private".
- Even when the sharing PC is off, joined PCs can view the last notes they received.
- Automatic backup is now on by default, and you can restore to any point in time from Settings > Backup.
- If the note file is damaged, a window at startup asks whether to restore from a backup.
- You can bring back a deleted note right away, and text written while disconnected is sent once you reconnect.
- The connection status is always shown at the bottom of the main window.
- Simplified the connection window, the Settings window, the tray menu, and the image viewer.
- Text is rendered more smoothly.
- Key features can be used from the keyboard, such as Ctrl+N for a new note and Ctrl+F for search.
"""
