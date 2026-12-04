import os, sys, sqlite3, hashlib, secrets, shutil, csv
from pathlib import Path
from datetime import datetime, date
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

APP_NAME = 'Vednan Purchase Register'
APP_DIR = Path(os.getenv('LOCALAPPDATA') or Path.home()) / 'VednanPurchaseRegister'
DB_PATH = APP_DIR / 'vednan_purchase_register.db'
BANKS = ['Access Bank', 'Stanbic Bank', 'GCB Bank', 'Absa Bank', 'Ecobank', 'Fidelity Bank', 'CalBank', 'Zenith Bank', 'Other']
PAYMENT_MODES = ['Cheque', 'MoMo', 'Cash']


def hash_pin(pin, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), salt, 250000)
    return salt.hex(), digest.hex()


def verify_pin(pin, salt_hex, hash_hex):
    _, digest = hash_pin(pin, bytes.fromhex(salt_hex))
    return secrets.compare_digest(digest, hash_hex)


class Store:
    def __init__(self):
        APP_DIR.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(DB_PATH)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('Administrator','Staff')),
          salt TEXT NOT NULL, pin_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS suppliers (
          id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, phone TEXT DEFAULT '', notes TEXT DEFAULT '',
          active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS purchases (
          id INTEGER PRIMARY KEY, purchase_date TEXT NOT NULL, supplier_id INTEGER NOT NULL,
          amount REAL NOT NULL CHECK(amount > 0), payment_mode TEXT NOT NULL,
          bank TEXT DEFAULT '', cheque_number TEXT DEFAULT '', date_cleared TEXT DEFAULT '',
          momo_reference TEXT DEFAULT '', notes TEXT DEFAULT '', entered_by INTEGER NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY(supplier_id) REFERENCES suppliers(id), FOREIGN KEY(entered_by) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS general_suppliers (
          id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, phone TEXT DEFAULT '', notes TEXT DEFAULT '',
          active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS general_purchases (
          id INTEGER PRIMARY KEY, purchase_date TEXT NOT NULL, item TEXT NOT NULL,
          quantity REAL NOT NULL CHECK(quantity > 0), unit_cost REAL NOT NULL CHECK(unit_cost >= 0),
          total_cost REAL NOT NULL CHECK(total_cost > 0), supplier_id INTEGER,
          payment_mode TEXT NOT NULL, bank TEXT DEFAULT '', cheque_number TEXT DEFAULT '',
          date_cleared TEXT DEFAULT '', momo_reference TEXT DEFAULT '', notes TEXT DEFAULT '',
          entered_by INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          FOREIGN KEY(supplier_id) REFERENCES general_suppliers(id), FOREIGN KEY(entered_by) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS audit_log (
          id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, action TEXT NOT NULL,
          details TEXT NOT NULL, logged_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id)
        );
        ''')
        self.db.commit()

    def log(self, user_id, action, details):
        self.db.execute('INSERT INTO audit_log(user_id,action,details,logged_at) VALUES(?,?,?,?)',
                        (user_id, action, details, datetime.now().isoformat(timespec='seconds')))
        self.db.commit()

    def user_count(self):
        return self.db.execute('SELECT COUNT(*) FROM users').fetchone()[0]

    def add_user(self, username, display, role, pin):
        salt, digest = hash_pin(pin)
        self.db.execute('INSERT INTO users(username,display_name,role,salt,pin_hash,created_at) VALUES(?,?,?,?,?,?)',
                        (username.lower(), display, role, salt, digest, datetime.now().isoformat(timespec='seconds')))
        self.db.commit()

    def authenticate(self, username, pin):
        row = self.db.execute('SELECT * FROM users WHERE username=? AND active=1', (username.lower(),)).fetchone()
        if row and verify_pin(pin, row['salt'], row['pin_hash']):
            return row
        return None

    def suppliers(self, active_only=True):
        q = 'SELECT * FROM suppliers' + (' WHERE active=1' if active_only else '') + ' ORDER BY name COLLATE NOCASE'
        return self.db.execute(q).fetchall()

    def add_supplier(self, name, phone='', notes=''):
        self.db.execute('INSERT INTO suppliers(name,phone,notes,created_at) VALUES(?,?,?,?)',
                        (name.strip(), phone.strip(), notes.strip(), datetime.now().isoformat(timespec='seconds')))
        self.db.commit()

    def update_supplier(self, supplier_id, name, phone='', notes=''):
        self.db.execute('UPDATE suppliers SET name=?,phone=?,notes=? WHERE id=?',
                        (name.strip(), phone.strip(), notes.strip(), supplier_id))
        self.db.commit()

    def remove_supplier(self, supplier_id):
        used = self.db.execute('SELECT COUNT(*) FROM purchases WHERE supplier_id=?', (supplier_id,)).fetchone()[0]
        if used:
            self.db.execute('UPDATE suppliers SET active=0 WHERE id=?', (supplier_id,))
            action = 'archived'
        else:
            self.db.execute('DELETE FROM suppliers WHERE id=?', (supplier_id,))
            action = 'deleted'
        self.db.commit()
        return action, used

    def save_purchase(self, data, user_id, purchase_id=None):
        now = datetime.now().isoformat(timespec='seconds')
        if purchase_id:
            self.db.execute('''UPDATE purchases SET purchase_date=?,supplier_id=?,amount=?,payment_mode=?,bank=?,
              cheque_number=?,date_cleared=?,momo_reference=?,notes=?,updated_at=? WHERE id=?''',
              (data['purchase_date'], data['supplier_id'], data['amount'], data['payment_mode'], data['bank'],
               data['cheque_number'], data['date_cleared'], data['momo_reference'], data['notes'], now, purchase_id))
            action = 'Updated purchase'; details = f"Purchase #{purchase_id}"
        else:
            self.db.execute('''INSERT INTO purchases(purchase_date,supplier_id,amount,payment_mode,bank,cheque_number,
              date_cleared,momo_reference,notes,entered_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
              (data['purchase_date'], data['supplier_id'], data['amount'], data['payment_mode'], data['bank'],
               data['cheque_number'], data['date_cleared'], data['momo_reference'], data['notes'], user_id, now, now))
            action = 'Added purchase'; details = f"{data['purchase_date']} | {data['amount']:.2f} | supplier ID {data['supplier_id']}"
        self.db.commit(); self.log(user_id, action, details)

    def purchases(self, search=''):
        sql = '''SELECT p.*, s.name supplier, u.display_name entered_name FROM purchases p
                 JOIN suppliers s ON s.id=p.supplier_id JOIN users u ON u.id=p.entered_by'''
        params = []
        if search:
            sql += ''' WHERE s.name LIKE ? OR p.cheque_number LIKE ? OR p.bank LIKE ? OR p.payment_mode LIKE ? OR p.momo_reference LIKE ?'''
            params = [f'%{search}%'] * 5
        return self.db.execute(sql + ' ORDER BY p.purchase_date DESC, p.id DESC', params).fetchall()

    def totals(self):
        total = self.db.execute('SELECT COALESCE(SUM(amount),0) FROM purchases').fetchone()[0]
        count = self.db.execute('SELECT COUNT(*) FROM purchases').fetchone()[0]
        pending = self.db.execute("SELECT COUNT(*) FROM purchases WHERE payment_mode='Cheque' AND date_cleared='' ").fetchone()[0]
        return total, count, pending


    def general_suppliers(self):
        return self.db.execute('SELECT * FROM general_suppliers WHERE active=1 ORDER BY name COLLATE NOCASE').fetchall()

    def add_general_supplier(self, name, phone='', notes=''):
        self.db.execute('INSERT INTO general_suppliers(name,phone,notes,created_at) VALUES(?,?,?,?)',
                        (name.strip(), phone.strip(), notes.strip(), datetime.now().isoformat(timespec='seconds')))
        self.db.commit()

    def update_general_supplier(self, supplier_id, name, phone='', notes=''):
        self.db.execute('UPDATE general_suppliers SET name=?,phone=?,notes=? WHERE id=?',
                        (name.strip(), phone.strip(), notes.strip(), supplier_id))
        self.db.commit()

    def remove_general_supplier(self, supplier_id):
        used = self.db.execute('SELECT COUNT(*) FROM general_purchases WHERE supplier_id=?', (supplier_id,)).fetchone()[0]
        if used:
            self.db.execute('UPDATE general_suppliers SET active=0 WHERE id=?', (supplier_id,))
            action = 'archived'
        else:
            self.db.execute('DELETE FROM general_suppliers WHERE id=?', (supplier_id,))
            action = 'deleted'
        self.db.commit()
        return action, used

    def save_general_purchase(self, data, user_id, purchase_id=None):
        now=datetime.now().isoformat(timespec='seconds')
        vals=(data['purchase_date'],data['item'],data['quantity'],data['unit_cost'],data['total_cost'],data['supplier_id'],
              data['payment_mode'],data['bank'],data['cheque_number'],data['date_cleared'],data['momo_reference'],data['notes'])
        if purchase_id:
            self.db.execute('''UPDATE general_purchases SET purchase_date=?,item=?,quantity=?,unit_cost=?,total_cost=?,supplier_id=?,
              payment_mode=?,bank=?,cheque_number=?,date_cleared=?,momo_reference=?,notes=?,updated_at=? WHERE id=?''', vals+(now,purchase_id))
            action='Updated general purchase'; details=f'General purchase #{purchase_id}'
        else:
            self.db.execute('''INSERT INTO general_purchases(purchase_date,item,quantity,unit_cost,total_cost,supplier_id,payment_mode,bank,
              cheque_number,date_cleared,momo_reference,notes,entered_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
              vals+(user_id,now,now))
            action='Added general purchase'; details=f"{data['purchase_date']} | {data['item']} | {data['total_cost']:.2f}"
        self.db.commit(); self.log(user_id,action,details)

    def general_purchases(self, search=''):
        sql='''SELECT g.*,COALESCE(s.name,'—') supplier,u.display_name entered_name FROM general_purchases g
               LEFT JOIN general_suppliers s ON s.id=g.supplier_id JOIN users u ON u.id=g.entered_by'''
        params=[]
        if search:
            sql+=' WHERE g.item LIKE ? OR s.name LIKE ? OR g.cheque_number LIKE ? OR g.bank LIKE ? OR g.payment_mode LIKE ?'
            params=[f'%{search}%']*5
        return self.db.execute(sql+' ORDER BY g.purchase_date DESC,g.id DESC',params).fetchall()

    def close(self): self.db.close()


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title(APP_NAME); self.geometry('1180x760'); self.minsize(980,650)
        self.configure(bg='#f3f6f5'); self.store=Store(); self.user=None; self.selected_purchase=None
        self.style=ttk.Style(self); self.style.theme_use('clam')
        self.style.configure('Treeview', rowheight=29, font=('Segoe UI',10), background='white', fieldbackground='white')
        self.style.configure('Treeview.Heading', font=('Segoe UI Semibold',10), background='#e7eeeb')
        self.style.configure('TButton', font=('Segoe UI',10), padding=7)
        self.style.configure('Accent.TButton', background='#174d3d', foreground='white')
        self.style.map('Accent.TButton', background=[('active','#23634f')])
        if self.store.user_count()==0: self.first_admin_setup()
        self.login_screen()

    def clear(self):
        for w in self.winfo_children(): w.destroy()

    def first_admin_setup(self):
        messagebox.showinfo('First-time setup','Create the first Administrator account. This account can add approved staff users.')
        while True:
            username=simpledialog.askstring('Administrator setup','Administrator username:',parent=self)
            if username is None: sys.exit(0)
            display=simpledialog.askstring('Administrator setup','Administrator display name:',parent=self)
            pin=simpledialog.askstring('Administrator setup','Create a 6-digit PIN:',show='*',parent=self)
            confirm=simpledialog.askstring('Administrator setup','Confirm PIN:',show='*',parent=self)
            if username.strip() and display and pin and pin.isdigit() and len(pin)==6 and pin==confirm:
                try: self.store.add_user(username.strip(),display.strip(),'Administrator',pin); break
                except sqlite3.IntegrityError: messagebox.showerror('Setup','That username already exists.')
            else: messagebox.showerror('Setup','Please provide a username, display name and matching 6-digit PIN.')

    def login_screen(self):
        self.clear(); outer=tk.Frame(self,bg='#f3f6f5'); outer.pack(expand=True,fill='both')
        card=tk.Frame(outer,bg='white',padx=42,pady=38,highlightbackground='#dce5e0',highlightthickness=1)
        card.place(relx=.5,rely=.5,anchor='center')
        tk.Label(card,text='VEDNAN',font=('Segoe UI',13,'bold'),fg='#174d3d',bg='white').pack(anchor='w')
        tk.Label(card,text='Purchase Register',font=('Segoe UI',25,'bold'),fg='#182b25',bg='white').pack(anchor='w',pady=(2,4))
        tk.Label(card,text='Medication procurement & payment records',font=('Segoe UI',10),fg='#718078',bg='white').pack(anchor='w',pady=(0,24))
        tk.Label(card,text='Username',bg='white',fg='#34443d').pack(anchor='w')
        u=ttk.Entry(card,width=36); u.pack(pady=(5,14),ipady=5)
        tk.Label(card,text='6-digit PIN',bg='white',fg='#34443d').pack(anchor='w')
        p=ttk.Entry(card,width=36,show='*'); p.pack(pady=(5,18),ipady=5)
        def login():
            user=self.store.authenticate(u.get().strip(),p.get().strip())
            if not user: messagebox.showerror('Sign in failed','Username or PIN is incorrect.'); return
            self.user=user; self.store.log(user['id'],'Signed in','Successful sign-in'); self.main_screen()
        ttk.Button(card,text='Sign in',style='Accent.TButton',command=login).pack(fill='x')
        p.bind('<Return>',lambda e:login()); u.focus_set()
        tk.Label(card,text='Records are stored locally on this Windows computer.',bg='white',fg='#87938d',font=('Segoe UI',9)).pack(pady=(18,0))

    def main_screen(self):
        self.clear()
        top=tk.Frame(self,bg='#173f33',height=76); top.pack(fill='x'); top.pack_propagate(False)
        tk.Label(top,text='VEDNAN',bg='#173f33',fg='white',font=('Segoe UI',11,'bold')).pack(anchor='w',padx=24,pady=(12,0))
        tk.Label(top,text='Purchase Register',bg='#173f33',fg='white',font=('Segoe UI',19,'bold')).pack(anchor='w',padx=24)
        right=tk.Frame(top,bg='#173f33'); right.place(relx=1,rely=.5,anchor='e',x=-22)
        tk.Label(right,text=f"{self.user['display_name']}  ·  {self.user['role']}",bg='#173f33',fg='#e0ebe5',font=('Segoe UI',9)).pack(side='left',padx=10)
        ttk.Button(right,text='Sign out',command=self.login_screen).pack(side='left')
        body=tk.Frame(self,bg='#f3f6f5'); body.pack(fill='both',expand=True,padx=22,pady=18)
        nav=tk.Frame(body,bg='#f3f6f5'); nav.pack(fill='x',pady=(0,14))
        self.content=tk.Frame(body,bg='#f3f6f5'); self.content.pack(fill='both',expand=True)
        for label,fn in [('Dashboard',self.dashboard),('Medication Entry',self.new_entry),('Medication Register',self.register),('General Item Entry',self.general_entry),('General Item Register',self.general_register),('Suppliers',self.supplier_page),('Reports & Backup',self.reports)]:
            ttk.Button(nav,text=label,command=fn).pack(side='left',padx=(0,7))
        if self.user['role']=='Administrator': ttk.Button(nav,text='Staff Accounts',command=self.staff_page).pack(side='left')
        self.dashboard()

    def clear_content(self):
        for w in self.content.winfo_children(): w.destroy()

    def heading(self,title,subtitle=''):
        tk.Label(self.content,text=title,font=('Segoe UI',21,'bold'),bg='#f3f6f5',fg='#1b3028').pack(anchor='w')
        if subtitle: tk.Label(self.content,text=subtitle,font=('Segoe UI',10),bg='#f3f6f5',fg='#6c7b73').pack(anchor='w',pady=(2,14))

    def dashboard(self):
        self.clear_content(); self.heading('Dashboard','Overview of medication and general purchases.')
        total,count,pending=self.store.totals(); gtotal=self.store.db.execute('SELECT COALESCE(SUM(total_cost),0) FROM general_purchases').fetchone()[0]; gcount=self.store.db.execute('SELECT COUNT(*) FROM general_purchases').fetchone()[0]; gpending=self.store.db.execute("SELECT COUNT(*) FROM general_purchases WHERE payment_mode='Cheque' AND date_cleared=''").fetchone()[0]; total+=gtotal; count+=gcount; pending+=gpending; cards=tk.Frame(self.content,bg='#f3f6f5'); cards.pack(fill='x',pady=4)
        for title,value,sub in [('Combined expenditure',f'GH₵ {total:,.2f}','Medication + general items'),('Purchase records',str(count),'Across both registers'),('Cheques pending',str(pending),'Across both registers')]:
            c=tk.Frame(cards,bg='white',padx=18,pady=16,highlightbackground='#e0e8e3',highlightthickness=1); c.pack(side='left',fill='x',expand=True,padx=(0,12))
            tk.Label(c,text=title,bg='white',fg='#718078',font=('Segoe UI',10)).pack(anchor='w')
            tk.Label(c,text=value,bg='white',fg='#173f33',font=('Segoe UI',22,'bold')).pack(anchor='w',pady=5)
            tk.Label(c,text=sub,bg='white',fg='#8a9690',font=('Segoe UI',9)).pack(anchor='w')
        tk.Label(self.content,text='Recent medication purchases',font=('Segoe UI',14,'bold'),bg='#f3f6f5',fg='#1b3028').pack(anchor='w',pady=(22,8))
        self.purchase_tree(self.content,self.store.purchases()[:8],height=8)

    def purchase_tree(self,parent,rows,height=12):
        cols=('date','supplier','amount','mode','bank','cheque','cleared','entered')
        tree=ttk.Treeview(parent,columns=cols,show='headings',height=height)
        names={'date':'Purchase date','supplier':'Supplier','amount':'Amount (GH₵)','mode':'Payment','bank':'Bank','cheque':'Cheque no.','cleared':'Date cleared','entered':'Entered by'}
        widths={'date':105,'supplier':190,'amount':125,'mode':90,'bank':115,'cheque':90,'cleared':110,'entered':120}
        for c in cols: tree.heading(c,text=names[c]); tree.column(c,width=widths[c],anchor='w' if c in ('supplier','bank','entered') else 'center')
        for r in rows:
            tree.insert('', 'end', iid=str(r['id']), values=(r['purchase_date'],r['supplier'],f"{r['amount']:,.2f}",r['payment_mode'],r['bank'] or '—',r['cheque_number'] or '—',r['date_cleared'] or ('Pending' if r['payment_mode']=='Cheque' else '—'),r['entered_name']))
        tree.pack(fill='both',expand=True)
        return tree

    def new_entry(self, purchase=None):
        self.clear_content(); editing=purchase is not None; self.heading('Edit purchase' if editing else 'New purchase entry','Enter the supplier, purchase amount and payment details.')
        form=tk.Frame(self.content,bg='white',padx=22,pady=20,highlightbackground='#e0e8e3',highlightthickness=1); form.pack(fill='x',anchor='n')
        form.columnconfigure(1,weight=1); form.columnconfigure(3,weight=1)
        fields={}
        def label(text,row,col): tk.Label(form,text=text,bg='white',fg='#34443d',font=('Segoe UI',10)).grid(row=row,column=col,sticky='w',padx=(0,10),pady=9)
        def entry(key,row,col,width=30,default=''):
            v=tk.StringVar(value=default); w=ttk.Entry(form,textvariable=v,width=width); w.grid(row=row,column=col+1,sticky='ew',padx=(0,20),pady=7,ipady=4); fields[key]=v; return w
        def combo(key,row,col,values,default=''):
            v=tk.StringVar(value=default); w=ttk.Combobox(form,textvariable=v,values=values,state='readonly'); w.grid(row=row,column=col+1,sticky='ew',padx=(0,20),pady=7,ipady=3); fields[key]=v; return w
        label('Purchase date (YYYY-MM-DD)',0,0); entry('date',0,0,default=purchase['purchase_date'] if editing else date.today().isoformat())
        label('Supplier / Company',0,2); suppliers=self.store.suppliers(); supplier_names=[s['name'] for s in suppliers]
        supplier_default=purchase['supplier'] if editing else (supplier_names[0] if supplier_names else '')
        supplier_combo=combo('supplier',0,2,supplier_names,supplier_default)
        label('Amount (GH₵)',1,0); entry('amount',1,0,default=str(purchase['amount']) if editing else '')
        label('Mode of payment',1,2); mode_combo=combo('mode',1,2, PAYMENT_MODES, purchase['payment_mode'] if editing else 'Cheque')
        label('Bank (cheque only)',2,0); bank_combo=combo('bank',2,0,BANKS,purchase['bank'] if editing else 'Access Bank')
        label('Cheque number',2,2); cheque_entry=entry('cheque',2,2,default=purchase['cheque_number'] if editing else '')
        label('Date cleared (YYYY-MM-DD)',3,0); cleared_entry=entry('cleared',3,0,default=purchase['date_cleared'] if editing else '')
        label('MoMo reference (optional)',3,2); momo_entry=entry('momo',3,2,default=purchase['momo_reference'] if editing else '')
        label('Notes (optional)',4,0); notes_entry=entry('notes',4,0,default=purchase['notes'] if editing else '')
        helptext=tk.Label(form,text='For a cheque, enter the issuing bank and cheque number. Leave Date cleared blank while it is outstanding.',bg='white',fg='#7b8982',font=('Segoe UI',9)); helptext.grid(row=5,column=0,columnspan=4,sticky='w',pady=(8,14))
        def refresh(*_):
            is_cheque=fields['mode'].get()=='Cheque'
            bank_combo.configure(state='readonly' if is_cheque else 'disabled'); cheque_entry.configure(state='normal' if is_cheque else 'disabled'); cleared_entry.configure(state='normal' if is_cheque else 'disabled')
            momo_entry.configure(state='normal' if fields['mode'].get()=='MoMo' else 'disabled')
        mode_combo.bind('<<ComboboxSelected>>',refresh); refresh()
        def save():
            try:
                d=datetime.strptime(fields['date'].get().strip(),'%Y-%m-%d').date()
                amt=float(fields['amount'].get().replace(',','').strip())
                if amt<=0: raise ValueError('Amount must be greater than zero.')
                supplier=next((s for s in suppliers if s['name']==fields['supplier'].get()),None)
                if not supplier: raise ValueError('Please select a supplier. Add one in Suppliers if it is not listed.')
                mode=fields['mode'].get(); bank=fields['bank'].get() if mode=='Cheque' else ''; cheque=fields['cheque'].get().strip() if mode=='Cheque' else ''; cleared=fields['cleared'].get().strip() if mode=='Cheque' else ''; momo=fields['momo'].get().strip() if mode=='MoMo' else ''
                if mode=='Cheque' and (not bank or not cheque): raise ValueError('For cheque payments, bank and cheque number are required.')
                if cleared: datetime.strptime(cleared,'%Y-%m-%d')
                data={'purchase_date':d.isoformat(),'supplier_id':supplier['id'],'amount':amt,'payment_mode':mode,'bank':bank,'cheque_number':cheque,'date_cleared':cleared,'momo_reference':momo,'notes':fields['notes'].get().strip()}
                self.store.save_purchase(data,self.user['id'],purchase['id'] if editing else None)
                messagebox.showinfo('Saved','Purchase record saved successfully.'); self.register()
            except ValueError as e: messagebox.showerror('Check entry',str(e))
        buttons=tk.Frame(form,bg='white'); buttons.grid(row=6,column=0,columnspan=4,sticky='e')
        ttk.Button(buttons,text='Cancel',command=self.register).pack(side='right',padx=5)
        ttk.Button(buttons,text='Save purchase',style='Accent.TButton',command=save).pack(side='right',padx=5)
        if not suppliers: messagebox.showwarning('No suppliers yet','Add at least one supplier before recording a purchase.')

    def register(self):
        self.clear_content(); self.heading('Purchase register','Search, review and edit previously recorded purchases.')
        bar=tk.Frame(self.content,bg='#f3f6f5'); bar.pack(fill='x',pady=(0,10))
        q=tk.StringVar(); search=ttk.Entry(bar,textvariable=q,width=40); search.pack(side='left',ipady=5)
        ttk.Button(bar,text='Search',command=lambda:refresh()).pack(side='left',padx=7)
        ttk.Button(bar,text='Show all',command=lambda:(q.set(''),refresh())).pack(side='left')
        tree_holder=tk.Frame(self.content,bg='#f3f6f5'); tree_holder.pack(fill='both',expand=True)
        def refresh():
            for w in tree_holder.winfo_children(): w.destroy()
            tree=self.purchase_tree(tree_holder,self.store.purchases(q.get().strip()),height=15)
            def edit(_=None):
                sel=tree.selection()
                if not sel: return
                row=self.store.db.execute('''SELECT p.*,s.name supplier FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE p.id=?''',(int(sel[0]),)).fetchone()
                self.new_entry(row)
            tree.bind('<Double-1>',edit)
            ttk.Button(bar,text='Edit selected',command=edit).pack(side='right')
        search.bind('<Return>',lambda e:refresh()); refresh()

    def general_entry(self, purchase=None):
        self.clear_content(); editing=purchase is not None
        self.heading('Edit general purchase' if editing else 'New general purchase','Record non-medication purchases such as stationery, equipment and supplies.')
        form=tk.Frame(self.content,bg='white',padx=22,pady=20,highlightbackground='#e0e8e3',highlightthickness=1); form.pack(fill='x',anchor='n')
        form.columnconfigure(1,weight=1); form.columnconfigure(3,weight=1); fields={}
        def label(text,row,col): tk.Label(form,text=text,bg='white',fg='#34443d',font=('Segoe UI',10)).grid(row=row,column=col,sticky='w',padx=(0,10),pady=8)
        def entry(key,row,col,default=''):
            v=tk.StringVar(value=default); w=ttk.Entry(form,textvariable=v); w.grid(row=row,column=col+1,sticky='ew',padx=(0,20),pady=6,ipady=4); fields[key]=v; return w
        def combo(key,row,col,values,default=''):
            v=tk.StringVar(value=default); w=ttk.Combobox(form,textvariable=v,values=values,state='readonly'); w.grid(row=row,column=col+1,sticky='ew',padx=(0,20),pady=6,ipady=3); fields[key]=v; return w
        label('Purchase date (YYYY-MM-DD)',0,0); entry('date',0,0,purchase['purchase_date'] if editing else date.today().isoformat())
        label('Item / Description',0,2); entry('item',0,2,purchase['item'] if editing else '')
        label('Quantity',1,0); entry('quantity',1,0,str(purchase['quantity']) if editing else '1')
        label('Unit cost (GH₵)',1,2); entry('unit',1,2,f"{purchase['unit_cost']:.2f}" if editing else '')
        label('Total cost (GH₵)',2,0); total_var=tk.StringVar(value=f"{purchase['total_cost']:.2f}" if editing else ''); total_widget=ttk.Entry(form,textvariable=total_var); total_widget.grid(row=2,column=1,sticky='ew',padx=(0,20),pady=6,ipady=4); fields['total']=total_var
        label('Supplier (optional)',2,2); sups=self.store.general_suppliers(); sup_names=['']+[x['name'] for x in sups]; default_sup=purchase['supplier'] if editing else ''; sup_combo=combo('supplier',2,2,sup_names,default_sup)
        label('Mode of payment',3,0); mode=combo('mode',3,0,PAYMENT_MODES,purchase['payment_mode'] if editing else 'Cheque')
        label('Bank (cheque only)',3,2); bank=combo('bank',3,2,BANKS,purchase['bank'] if editing else 'Access Bank')
        label('Cheque number',4,0); chq=entry('cheque',4,0,purchase['cheque_number'] if editing else '')
        label('Date cleared (YYYY-MM-DD)',4,2); clr=entry('cleared',4,2,purchase['date_cleared'] if editing else '')
        label('MoMo reference',5,0); momo=entry('momo',5,0,purchase['momo_reference'] if editing else '')
        label('Notes (optional)',5,2); notes=entry('notes',5,2,purchase['notes'] if editing else '')
        def calc(*_):
            try:
                q=float(fields['quantity'].get()); u=float(fields['unit'].get());
                if q>0 and u>=0: total_var.set(f'{q*u:.2f}')
            except Exception: pass
        fields['quantity'].trace_add('write',calc); fields['unit'].trace_add('write',calc)
        def refresh(*_):
            is_ch=fields['mode'].get()=='Cheque'
            bank.configure(state='readonly' if is_ch else 'disabled'); chq.configure(state='normal' if is_ch else 'disabled'); clr.configure(state='normal' if is_ch else 'disabled'); momo.configure(state='normal' if fields['mode'].get()=='MoMo' else 'disabled')
        mode.bind('<<ComboboxSelected>>',refresh); refresh()
        tk.Label(form,text='Total is calculated as quantity × unit cost. You can adjust it if needed.',bg='white',fg='#7b8982',font=('Segoe UI',9)).grid(row=6,column=0,columnspan=4,sticky='w',pady=(8,12))
        def save():
            try:
                d=datetime.strptime(fields['date'].get().strip(),'%Y-%m-%d').date(); item=fields['item'].get().strip(); q=float(fields['quantity'].get()); unit=float(fields['unit'].get()); total=float(fields['total'].get()); m=fields['mode'].get()
                if not item: raise ValueError('Enter an item description.')
                if q<=0 or unit<0 or total<=0: raise ValueError('Quantity and total must be positive; unit cost cannot be negative.')
                if fields['cleared'].get().strip(): datetime.strptime(fields['cleared'].get().strip(),'%Y-%m-%d')
                sup=next((x for x in sups if x['name']==fields['supplier'].get()),None); b=fields['bank'].get() if m=='Cheque' else ''; c=fields['cheque'].get().strip() if m=='Cheque' else ''; cl=fields['cleared'].get().strip() if m=='Cheque' else ''; mm=fields['momo'].get().strip() if m=='MoMo' else ''
                if m=='Cheque' and (not b or not c): raise ValueError('For cheque payments, bank and cheque number are required.')
                data={'purchase_date':d.isoformat(),'item':item,'quantity':q,'unit_cost':unit,'total_cost':total,'supplier_id':sup['id'] if sup else None,'payment_mode':m,'bank':b,'cheque_number':c,'date_cleared':cl,'momo_reference':mm,'notes':fields['notes'].get().strip()}
                self.store.save_general_purchase(data,self.user['id'],purchase['id'] if editing else None); messagebox.showinfo('Saved','General purchase saved successfully.'); self.general_register()
            except ValueError as e: messagebox.showerror('Check entry',str(e))
        buttons=tk.Frame(form,bg='white'); buttons.grid(row=7,column=0,columnspan=4,sticky='e')
        ttk.Button(buttons,text='Cancel',command=self.general_register).pack(side='right',padx=5); ttk.Button(buttons,text='Save item purchase',style='Accent.TButton',command=save).pack(side='right',padx=5)

    def general_tree(self,parent,rows,height=13):
        cols=('date','item','qty','unit','total','supplier','mode','bank','cheque','cleared','entered'); tree=ttk.Treeview(parent,columns=cols,show='headings',height=height)
        labels={'date':'Date','item':'Item / Description','qty':'Quantity','unit':'Unit cost','total':'Total cost (GH₵)','supplier':'Supplier','mode':'Payment','bank':'Bank','cheque':'Cheque no.','cleared':'Date cleared','entered':'Entered by'}
        widths={'date':95,'item':190,'qty':75,'unit':100,'total':125,'supplier':145,'mode':85,'bank':100,'cheque':85,'cleared':105,'entered':110}
        for c in cols: tree.heading(c,text=labels[c]); tree.column(c,width=widths[c],anchor='w' if c in ('item','supplier','entered') else 'center')
        for r in rows: tree.insert('','end',iid=str(r['id']),values=(r['purchase_date'],r['item'],r['quantity'],f"{r['unit_cost']:,.2f}",f"{r['total_cost']:,.2f}",r['supplier'],r['payment_mode'],r['bank'] or '—',r['cheque_number'] or '—',r['date_cleared'] or ('Pending' if r['payment_mode']=='Cheque' else '—'),r['entered_name']))
        tree.pack(fill='both',expand=True); return tree

    def general_register(self):
        self.clear_content(); self.heading('General purchase register','Search, review and edit non-medication purchases.')
        bar=tk.Frame(self.content,bg='#f3f6f5'); bar.pack(fill='x',pady=(0,10)); q=tk.StringVar(); search=ttk.Entry(bar,textvariable=q,width=40); search.pack(side='left',ipady=5)
        holder=tk.Frame(self.content,bg='#f3f6f5'); holder.pack(fill='both',expand=True)
        def refresh():
            for w in holder.winfo_children(): w.destroy()
            tree=self.general_tree(holder,self.store.general_purchases(q.get().strip()),height=15)
            def edit(_=None):
                sel=tree.selection()
                if not sel:return
                row=self.store.db.execute('''SELECT g.*,COALESCE(s.name,'') supplier FROM general_purchases g LEFT JOIN general_suppliers s ON s.id=g.supplier_id WHERE g.id=?''',(int(sel[0]),)).fetchone(); self.general_entry(row)
            tree.bind('<Double-1>',edit); ttk.Button(bar,text='Edit selected',command=edit).pack(side='right')
        ttk.Button(bar,text='Search',command=refresh).pack(side='left',padx=7); ttk.Button(bar,text='Show all',command=lambda:(q.set(''),refresh())).pack(side='left'); search.bind('<Return>',lambda e:refresh()); refresh()

    def supplier_page(self):
        self.clear_content(); self.heading('Supplier directory','Add, edit or remove suppliers. Suppliers linked to purchases are archived to protect historical records.')
        panel=tk.Frame(self.content,bg='white',padx=18,pady=16,highlightbackground='#e0e8e3',highlightthickness=1); panel.pack(fill='x')
        tk.Label(panel,text='Add a medication supplier',bg='white',font=('Segoe UI',12,'bold')).grid(row=0,column=0,columnspan=6,sticky='w',pady=(0,10))
        name=tk.StringVar(); phone=tk.StringVar(); notes=tk.StringVar()
        for i,(lab,var) in enumerate([('Company name',name),('Phone (optional)',phone),('Notes (optional)',notes)]):
            tk.Label(panel,text=lab,bg='white',fg='#526159').grid(row=1,column=i*2,sticky='w',padx=(0,6)); ttk.Entry(panel,textvariable=var,width=25).grid(row=1,column=i*2+1,sticky='ew',padx=(0,14),ipady=4)
        ttk.Button(panel,text='Add supplier',style='Accent.TButton',command=lambda:add_med()).grid(row=1,column=6)

        gp=tk.Frame(self.content,bg='white',padx=18,pady=12,highlightbackground='#e0e8e3',highlightthickness=1); gp.pack(fill='x',pady=(0,8))
        tk.Label(gp,text='Add a general-purchase supplier',bg='white',font=('Segoe UI',11,'bold')).pack(anchor='w')
        gn=tk.StringVar(); ttk.Entry(gp,textvariable=gn,width=42).pack(side='left',padx=(0,10),pady=8,ipady=4)
        ttk.Button(gp,text='Add general supplier',command=lambda:add_general()).pack(side='left')

        holder=tk.Frame(self.content,bg='#f3f6f5'); holder.pack(fill='both',expand=True,pady=12)
        def add_med():
            if not name.get().strip(): messagebox.showerror('Supplier','Enter a company name.'); return
            try:
                self.store.add_supplier(name.get(),phone.get(),notes.get()); self.store.log(self.user['id'],'Added supplier',name.get().strip())
                name.set(''); phone.set(''); notes.set(''); refresh()
            except sqlite3.IntegrityError: messagebox.showerror('Supplier','That supplier already exists.')
        def add_general():
            if not gn.get().strip(): messagebox.showerror('Supplier','Enter a supplier name.'); return
            try:
                self.store.add_general_supplier(gn.get()); self.store.log(self.user['id'],'Added general supplier',gn.get().strip())
                gn.set(''); refresh()
            except sqlite3.IntegrityError: messagebox.showerror('Supplier','That general supplier already exists.')
        def manage(tree, kind):
            sel=tree.selection()
            if not sel: messagebox.showwarning('Select supplier','Select a supplier from the list first.'); return
            sid=int(sel[0]); table='suppliers' if kind=='medication' else 'general_suppliers'
            row=self.store.db.execute(f'SELECT * FROM {table} WHERE id=?',(sid,)).fetchone()
            if not row: refresh(); return
            if kind=='medication':
                new_name=simpledialog.askstring('Edit supplier','Company name:',initialvalue=row['name'],parent=self)
                if new_name is None: return
                new_phone=simpledialog.askstring('Edit supplier','Phone:',initialvalue=row['phone'] or '',parent=self)
                if new_phone is None: return
                new_notes=simpledialog.askstring('Edit supplier','Notes:',initialvalue=row['notes'] or '',parent=self)
                if new_notes is None: return
            else:
                new_name=simpledialog.askstring('Edit supplier','Supplier name:',initialvalue=row['name'],parent=self)
                if new_name is None: return
                new_phone=row['phone'] or ''; new_notes=row['notes'] or ''
            if not new_name.strip(): messagebox.showerror('Supplier','Supplier name cannot be blank.'); return
            try:
                if kind=='medication': self.store.update_supplier(sid,new_name,new_phone,new_notes)
                else: self.store.update_general_supplier(sid,new_name,new_phone,new_notes)
                self.store.log(self.user['id'],'Edited supplier',f'{kind}: {row["name"]} -> {new_name.strip()}'); refresh()
            except sqlite3.IntegrityError: messagebox.showerror('Supplier','Another supplier already has that name.')
        def remove(tree, kind):
            sel=tree.selection()
            if not sel: messagebox.showwarning('Select supplier','Select a supplier from the list first.'); return
            sid=int(sel[0]); row=self.store.db.execute(('SELECT name FROM suppliers WHERE id=?' if kind=='medication' else 'SELECT name FROM general_suppliers WHERE id=?'),(sid,)).fetchone()
            if not row: refresh(); return
            if not messagebox.askyesno('Confirm removal',f'Remove "{row["name"]}" from the supplier list?\n\nIf it has existing purchases, it will be archived instead. Historical purchases will be preserved.',parent=self): return
            action,used=(self.store.remove_supplier(sid) if kind=='medication' else self.store.remove_general_supplier(sid))
            self.store.log(self.user['id'],('Archived' if action=='archived' else 'Deleted')+' supplier',f'{kind}: {row["name"]}; linked purchases: {used}')
            messagebox.showinfo('Supplier',f'Supplier {action}.' + (f' It is hidden from new entries; {used} historical purchase(s) remain intact.' if action=='archived' else ''))
            refresh()
        def build_section(parent, title, rows, kind):
            frame=tk.LabelFrame(parent,text=title,bg='#f3f6f5',padx=8,pady=8); frame.pack(fill='both',expand=True,pady=5)
            cols=('name','phone','notes'); tree=ttk.Treeview(frame,columns=cols,show='headings',height=5,selectmode='browse')
            for c,t,w in [('name','Supplier name',280),('phone','Phone',180),('notes','Notes',450)]: tree.heading(c,text=t); tree.column(c,width=w)
            for r in rows: tree.insert('','end',iid=str(r['id']),values=(r['name'],r['phone'],r['notes']))
            tree.pack(fill='both',expand=True)
            actions=tk.Frame(frame,bg='#f3f6f5'); actions.pack(fill='x',pady=(6,0))
            ttk.Button(actions,text='Edit selected',command=lambda:manage(tree,kind)).pack(side='left',padx=(0,6))
            ttk.Button(actions,text='Delete / archive selected',command=lambda:remove(tree,kind)).pack(side='left')
            return tree
        def refresh():
            for w in holder.winfo_children(): w.destroy()
            build_section(holder,'Medication suppliers',self.store.suppliers(), 'medication')
            build_section(holder,'General-purchase suppliers',self.store.general_suppliers(), 'general')
        refresh()

    def staff_page(self):
        if self.user['role']!='Administrator': return
        self.clear_content(); self.heading('Staff accounts','Create and manage approved users for this computer.')
        panel=tk.Frame(self.content,bg='white',padx=20,pady=18,highlightbackground='#e0e8e3',highlightthickness=1); panel.pack(fill='x')
        vals={}
        for i,(key,title) in enumerate([('username','Username'),('display','Staff name'),('pin','6-digit PIN')]):
            tk.Label(panel,text=title,bg='white').grid(row=0,column=i,sticky='w',padx=8); v=tk.StringVar(); vals[key]=v; ttk.Entry(panel,textvariable=v,show='*' if key=='pin' else '').grid(row=1,column=i,padx=8,pady=8,ipady=4,sticky='ew')
        role=tk.StringVar(value='Staff'); ttk.Combobox(panel,textvariable=role,values=['Staff','Administrator'],state='readonly',width=18).grid(row=1,column=3,padx=8)
        def create():
            if not vals['username'].get().strip() or not vals['display'].get().strip() or not vals['pin'].get().isdigit() or len(vals['pin'].get())!=6: messagebox.showerror('Account','Enter a username, name and 6-digit numeric PIN.'); return
            try: self.store.add_user(vals['username'].get().strip(),vals['display'].get().strip(),role.get(),vals['pin'].get()); self.store.log(self.user['id'],'Created user',vals['username'].get()); messagebox.showinfo('Account','User created.'); self.staff_page()
            except sqlite3.IntegrityError: messagebox.showerror('Account','That username already exists.')
        ttk.Button(panel,text='Create account',style='Accent.TButton',command=create).grid(row=1,column=4,padx=8)
        rows=self.store.db.execute('SELECT username,display_name,role,active FROM users ORDER BY display_name').fetchall()
        tree=ttk.Treeview(self.content,columns=('username','name','role','status'),show='headings',height=12)
        for c,t in [('username','Username'),('name','Name'),('role','Role'),('status','Status')]: tree.heading(c,text=t)
        for r in rows: tree.insert('','end',values=(r['username'],r['display_name'],r['role'],'Active' if r['active'] else 'Disabled'))
        tree.pack(fill='both',expand=True,pady=15)

    def reports(self):
        self.clear_content(); self.heading('Reports & backup','Export both registers, review monthly totals and protect the local database.')
        panel=tk.Frame(self.content,bg='white',padx=22,pady=22,highlightbackground='#e0e8e3',highlightthickness=1); panel.pack(fill='x')
        tk.Label(panel,text='Excel workbook',bg='white',font=('Segoe UI',14,'bold')).pack(anchor='w')
        tk.Label(panel,text='Creates a formatted workbook with separate medication and general-item registers, supplier summaries, payment summaries and monthly expenditure.',bg='white',fg='#68766f',font=('Segoe UI',10)).pack(anchor='w',pady=(4,12))
        ttk.Button(panel,text='Export to Excel (.xlsx)',style='Accent.TButton',command=self.export_excel).pack(anchor='w')
        ttk.Separator(panel).pack(fill='x',pady=20)
        tk.Label(panel,text='Database backup',bg='white',font=('Segoe UI',14,'bold')).pack(anchor='w')
        tk.Label(panel,text='Save a copy of the local database. Keep backups somewhere separate from this laptop.',bg='white',fg='#68766f',font=('Segoe UI',10)).pack(anchor='w',pady=(4,12))
        ttk.Button(panel,text='Back up database',command=self.backup).pack(anchor='w')
        ttk.Button(panel,text='Restore from backup',command=self.restore_backup).pack(anchor='w',pady=(8,0))
        tk.Label(self.content,text=f'Local database location: {DB_PATH}',bg='#f3f6f5',fg='#84918a',font=('Segoe UI',8),wraplength=1000).pack(anchor='w',pady=15)

    def restore_backup(self):
        path=filedialog.askopenfilename(filetypes=[('SQLite database','*.db'),('All files','*.*')])
        if not path:return
        if not messagebox.askyesno('Restore database','This replaces the current local records with the selected backup. Make a backup of the current database first. Continue?'):return
        try:
            src=sqlite3.connect(path); check=src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
            if not check: raise ValueError('The selected file is not a valid Vednan database backup.')
            # Restore through SQLite backup API while preserving the active connection.
            src.backup(self.store.db); src.close(); self.store.db.commit(); messagebox.showinfo('Restore complete','Backup restored. The application will restart to reload the restored records.'); self.store.close(); os.execl(sys.executable,sys.executable,*sys.argv)
        except Exception as e: messagebox.showerror('Restore failed',str(e))

    def export_excel(self):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
        except ImportError:
            messagebox.showerror('Excel export','Excel export requires openpyxl. Install it using the included install_requirements.bat file.'); return
        path=filedialog.asksaveasfilename(defaultextension='.xlsx',filetypes=[('Excel workbook','*.xlsx')],initialfile=f"Vednan_Purchase_Register_{date.today().isoformat()}.xlsx")
        if not path: return
        wb=Workbook(); ws=wb.active; ws.title='Purchase Register'
        headers=['Purchase Date','Supplier / Company','Amount (GH₵)','Mode of Payment','Bank','Cheque Number','Date Cleared','MoMo Reference','Notes','Entered By']
        ws.append([APP_NAME]); ws.merge_cells(start_row=1,start_column=1,end_row=1,end_column=len(headers)); ws['A1'].font=Font(bold=True,size=16,color='FFFFFF'); ws['A1'].fill=PatternFill('solid',fgColor='174D3D'); ws['A1'].alignment=Alignment(vertical='center'); ws.row_dimensions[1].height=30
        ws.append(headers)
        for c in ws[2]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57'); c.alignment=Alignment(wrap_text=True)
        rows=self.store.purchases()
        for r in reversed(rows): ws.append([r['purchase_date'],r['supplier'],r['amount'],r['payment_mode'],r['bank'],r['cheque_number'],r['date_cleared'] or ('Pending' if r['payment_mode']=='Cheque' else ''),r['momo_reference'],r['notes'],r['entered_name']])
        widths=[16,28,18,19,18,17,16,22,30,22]
        for i,w in enumerate(widths,1): ws.column_dimensions[get_column_letter(i)].width=w
        ws.freeze_panes='A3'; ws.auto_filter.ref=f'A2:J{ws.max_row}'
        for row in ws.iter_rows(min_row=3,min_col=3,max_col=3): row[0].number_format='"GH₵" #,##0.00'
        # Supplier summary
        ss=wb.create_sheet('Supplier Summary'); ss.append(['Supplier / Company','Number of Purchases','Total Amount (GH₵)'])
        for c in ss[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for r in self.store.db.execute('''SELECT s.name,COUNT(p.id) cnt,COALESCE(SUM(p.amount),0) total FROM suppliers s LEFT JOIN purchases p ON p.supplier_id=s.id GROUP BY s.id ORDER BY s.name'''):
            ss.append([r['name'],r['cnt'],r['total']])
        ss.column_dimensions['A'].width=32; ss.column_dimensions['B'].width=22; ss.column_dimensions['C'].width=24
        for row in ss.iter_rows(min_row=2,min_col=3,max_col=3): row[0].number_format='"GH₵" #,##0.00'
        # Payment summary
        ps=wb.create_sheet('Payment Summary'); ps.append(['Payment Method','Number of Purchases','Total Amount (GH₵)'])
        for c in ps[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for r in self.store.db.execute('SELECT payment_mode,COUNT(*) cnt,COALESCE(SUM(amount),0) total FROM purchases GROUP BY payment_mode ORDER BY payment_mode'):
            ps.append([r['payment_mode'],r['cnt'],r['total']])
        ps.append([]); ps.append(['Cheque clearance status','Number of Cheques','Amount (GH₵)'])
        for c in ps[ps.max_row]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for status,condition in [('Cleared',"date_cleared<>''"),('Pending',"date_cleared=''")]:
            r=self.store.db.execute(f"SELECT COUNT(*) cnt,COALESCE(SUM(amount),0) total FROM purchases WHERE payment_mode='Cheque' AND {condition}").fetchone(); ps.append([status,r['cnt'],r['total']])
        ps.column_dimensions['A'].width=30; ps.column_dimensions['B'].width=22; ps.column_dimensions['C'].width=24
        for row in ps.iter_rows(min_row=2):
            if len(row)>=3: row[2].number_format='"GH₵" #,##0.00'
        # General purchase register
        gs=wb.create_sheet('General Purchase Register'); gh=['Purchase Date','Item / Description','Quantity','Unit Cost (GH₵)','Total Cost (GH₵)','Supplier','Mode of Payment','Bank','Cheque Number','Date Cleared','MoMo Reference','Notes','Entered By']
        gs.append([APP_NAME+' — General Purchases']); gs.merge_cells(start_row=1,start_column=1,end_row=1,end_column=len(gh)); gs['A1'].font=Font(bold=True,size=16,color='FFFFFF'); gs['A1'].fill=PatternFill('solid',fgColor='174D3D'); gs.append(gh)
        for c in gs[2]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for r in reversed(self.store.general_purchases()): gs.append([r['purchase_date'],r['item'],r['quantity'],r['unit_cost'],r['total_cost'],r['supplier'],r['payment_mode'],r['bank'],r['cheque_number'],r['date_cleared'] or ('Pending' if r['payment_mode']=='Cheque' else ''),r['momo_reference'],r['notes'],r['entered_name']])
        for i,w in enumerate([16,30,12,18,18,26,19,18,17,16,22,30,22],1): gs.column_dimensions[get_column_letter(i)].width=w
        gs.freeze_panes='A3'; gs.auto_filter.ref=f'A2:M{gs.max_row}'
        for row in gs.iter_rows(min_row=3,min_col=4,max_col=5):
            for cell in row: cell.number_format='"GH₵" #,##0.00'
        # General supplier summary
        gss=wb.create_sheet('General Supplier Summary'); gss.append(['Supplier','Number of Purchases','Total Amount (GH₵)'])
        for c in gss[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for r in self.store.db.execute('''SELECT s.name,COUNT(g.id) cnt,COALESCE(SUM(g.total_cost),0) total FROM general_suppliers s LEFT JOIN general_purchases g ON g.supplier_id=s.id GROUP BY s.id ORDER BY s.name'''): gss.append([r['name'],r['cnt'],r['total']])
        gss.column_dimensions['A'].width=32; gss.column_dimensions['B'].width=22; gss.column_dimensions['C'].width=24
        for row in gss.iter_rows(min_row=2,min_col=3,max_col=3): row[0].number_format='"GH₵" #,##0.00'
        # General payment summary
        gps=wb.create_sheet('General Payment Summary'); gps.append(['Payment Method','Number of Purchases','Total Amount (GH₵)'])
        for c in gps[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        for r in self.store.db.execute('SELECT payment_mode,COUNT(*) cnt,COALESCE(SUM(total_cost),0) total FROM general_purchases GROUP BY payment_mode ORDER BY payment_mode'): gps.append([r['payment_mode'],r['cnt'],r['total']])
        gps.column_dimensions['A'].width=24; gps.column_dimensions['B'].width=22; gps.column_dimensions['C'].width=24
        for row in gps.iter_rows(min_row=2,min_col=3,max_col=3): row[0].number_format='"GH₵" #,##0.00'
        # Monthly combined expenditure
        ms=wb.create_sheet('Monthly Expenditure'); ms.append(['Month','Medication Purchases (GH₵)','General Purchases (GH₵)','Combined Total (GH₵)'])
        for c in ms[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='326B57')
        months=self.store.db.execute("SELECT month FROM (SELECT substr(purchase_date,1,7) month FROM purchases UNION SELECT substr(purchase_date,1,7) month FROM general_purchases) ORDER BY month").fetchall()
        for m in months:
            med=self.store.db.execute('SELECT COALESCE(SUM(amount),0) FROM purchases WHERE substr(purchase_date,1,7)=?',(m['month'],)).fetchone()[0]
            gen=self.store.db.execute('SELECT COALESCE(SUM(total_cost),0) FROM general_purchases WHERE substr(purchase_date,1,7)=?',(m['month'],)).fetchone()[0]
            ms.append([m['month'],med,gen,med+gen])
        for i,w in enumerate([16,28,28,24],1): ms.column_dimensions[get_column_letter(i)].width=w
        for row in ms.iter_rows(min_row=2,min_col=2,max_col=4):
            for cell in row: cell.number_format='"GH₵" #,##0.00'
        for sh in wb.worksheets:
            sh.sheet_view.showGridLines=False
            for row in sh.iter_rows():
                for cell in row: cell.alignment=Alignment(vertical='center',wrap_text=True)
        wb.save(path); self.store.log(self.user['id'],'Exported Excel',path); messagebox.showinfo('Export complete',f'Excel workbook saved to:\n{path}')

    def backup(self):
        path=filedialog.asksaveasfilename(defaultextension='.db',filetypes=[('SQLite database','*.db')],initialfile=f"Vednan_Backup_{date.today().isoformat()}.db")
        if not path: return
        self.store.db.commit(); dest=sqlite3.connect(path)
        self.store.db.backup(dest); dest.close(); self.store.log(self.user['id'],'Database backup',path)
        messagebox.showinfo('Backup complete',f'Database backup saved to:\n{path}')

    def on_close(self): self.store.close(); self.destroy()

if __name__=='__main__':
    app=App(); app.protocol('WM_DELETE_WINDOW',app.on_close); app.mainloop()
