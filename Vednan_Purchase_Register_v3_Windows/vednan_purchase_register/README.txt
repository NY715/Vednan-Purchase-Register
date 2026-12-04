VEDNAN PURCHASE REGISTER — WINDOWS DESKTOP APP
================================================

This application keeps two separate local procurement registers:
1. Medication Purchases — supplier, purchase date, amount, payment method,
   bank, cheque number, date cleared, MoMo reference and notes.
2. General Purchases — item, quantity, unit cost, calculated/editable total,
   optional general supplier, payment method and payment references.

CURRENCY: GH₵ Ghana Cedis
STORAGE: Local SQLite database on this Windows computer. No internet is
required for daily use.

FIRST-TIME SETUP (source version)
---------------------------------
1. Install Python 3.10 or newer from https://www.python.org/downloads/windows/.
   During installation, select "Add Python to PATH".
2. Extract this ZIP to a folder such as Documents\Vednan Purchase Register.
3. Double-click install_requirements.bat.
4. Double-click run_app.bat.
5. Create the first Administrator username, display name and 6-digit PIN.
6. The Administrator can create approved Staff accounts from Staff Accounts.

BUILD A WINDOWS EXECUTABLE
--------------------------
On a Windows computer with Python installed, double-click
build_windows_exe.bat. PyInstaller will create the app under dist\Vednan
Purchase Register. Test the generated folder on the target laptop before
using it for live records. Windows SmartScreen may display a warning for
unsigned, locally-built applications.

DATA LOCATION
-------------
%LOCALAPPDATA%\VednanPurchaseRegister\vednan_purchase_register.db
The database is separate from the program folder, so updating the program
will not normally overwrite the records. Back up the database regularly to
an external drive or another safe location.

EXCEL EXPORT
------------
The workbook includes medication and general-purchase registers, supplier
summaries, medication payment summary, and monthly combined expenditure.
Amounts are formatted in Ghana Cedis.

IMPORTANT
---------
This is a local single-computer application. Staff accounts are for users
who take turns using this laptop; they do not enable simultaneous access
from multiple computers. PINs should be kept private. Always maintain
separate backups and test restoring a backup before relying on it.
