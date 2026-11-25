# Local Setup Guide

Step-by-step setup for every team member. Takes about 30–45 minutes, mostly installers.
Steps are written for **Mac**; Windows differences are marked 🪟.

When you're done you will have: the repo on your computer, a Python environment, MySQL running with an empty `defense_supplier_db` database, and (optionally) the real data.

If a step fails, copy the **error message** (never your `.env` file) into the team chat or Claude.

---

## 1. Install the tools

| Tool | Where | Notes |
|---|---|---|
| **Git** | Mac: run `git --version` in Terminal; if missing, macOS offers to install it. 🪟 git-scm.com | |
| **Python 3** | python.org/downloads | 🪟 Tick **"Add Python to PATH"** in the installer. |
| **MySQL 8 Community Server** | dev.mysql.com/downloads | Mac: the macOS DMG. 🪟 MySQL Installer for Windows. **Write down the root password you choose during install. Nothing can show it to you later.** |
| **MySQL Workbench** | dev.mysql.com/downloads | Used for browsing tables and making the EER diagram. |
| **VS Code** (recommended) | code.visualstudio.com | |

**Already have MySQL from another class?** Skip the install. Use your existing root password, or see step 5 for creating a project user.

Check the current download pages for exact steps; installers change.

---

## 2. Get the repo

Open a terminal in the folder where you keep projects (**not** inside another repo), then:

```bash
git clone https://github.com/SijingDeng24/defense-supplier-db.git
cd defense-supplier-db
code .
```

You need to have **accepted your GitHub collaborator invite** first (check your email or github.com/notifications), because the repo is private.

From now on, run every command **inside the `defense-supplier-db` folder**. In VS Code, use **Terminal → New Terminal**; it opens in the right place.

---

## 3. Create your `.env` file

`.env` holds your passwords and keys. It is listed in `.gitignore`, so Git never uploads it.

```bash
cp .env.example .env
```

🪟 `copy .env.example .env`

Open `.env` in VS Code and fill in:

```
SAM_API_KEY=your_key_here
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_mysql_root_password
DB_NAME=defense_supplier_db
```

- **`DB_PASSWORD`:** the MySQL root password from step 1. Write it with no quotes and no spaces around `=`. **If it contains `#`, spaces, or quotes, wrap it in single quotes:** `DB_PASSWORD='my#pass word'`.
- **`DB_NAME`:** leave as `defense_supplier_db`.
- **`SAM_API_KEY`:** only needed by whoever works on SAM.gov data (issue #10). Everyone else can leave the placeholder. To get one: sign in at sam.gov and request a public API key from your account profile (check SAM.gov's current instructions; the steps change). Approval can take time.

**Save the file (Cmd+S / 🪟 Ctrl+S).**

Check Git is ignoring it:

```bash
git check-ignore -v .env
```

It should print a line ending in `.env`. Never paste or screenshot your `.env` anywhere.

---

## 4. Create the Python environment

A virtual environment (`.venv`) keeps this project's packages separate from the rest of your computer. It is gitignored.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

🪟
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Your prompt now starts with `(.venv)`. **Every time you open a new terminal, run the `activate` line again** before running project scripts. VS Code may offer to select `.venv` as the interpreter; say yes.

---

## 5. Connect to MySQL and create the database

Make sure MySQL is running (Mac: **System Settings → MySQL**, at the bottom of the sidebar. 🪟 it usually starts automatically as a Windows service).

```bash
python etl/check_db.py --create
```

✅ Success looks like:
```
Connected to MySQL 8.0.x at localhost as root
Created database 'defense_supplier_db'.
```

In Workbench, open your local connection and click refresh in the **Schemas** panel: `defense_supplier_db` appears (empty until the schema is loaded).

### If it fails

| Message | Cause | Fix |
|---|---|---|
| `Missing in .env: ...` | `.env` not saved, or lines missing | Save `.env`; check all four `DB_` lines exist |
| `Access denied for user 'root'@'localhost'` | Wrong password | See "Forgot the root password?" below |
| `Can't connect to MySQL server` | MySQL isn't running | Start it (see above) and retry |
| `ModuleNotFoundError: No module named 'mysql'` | Virtual environment not active | Run the `activate` line from step 4 |
| `python: command not found` (Mac) | | Use `python3`, or activate `.venv` first |

**Forgot the root password?**
1. In Workbench, click your local connection. If it opens **without asking**, the password is saved in your Mac's **Keychain Access** app: search `Mysql`, open the entry, tick **Show password**.
2. If Workbench opens the connection, you can instead create a separate login just for this project. In a Workbench query tab, run (choose your own password):
   ```sql
   CREATE DATABASE IF NOT EXISTS defense_supplier_db CHARACTER SET utf8mb4;
   CREATE USER 'dsdb_app'@'localhost' IDENTIFIED BY 'choose-a-password';
   GRANT ALL PRIVILEGES ON defense_supplier_db.* TO 'dsdb_app'@'localhost';
   GRANT ALL PRIVILEGES ON defense_supplier_db_test.* TO 'dsdb_app'@'localhost';
   ```
   The second `GRANT` lets `python etl/load.py --test` create its separate test database, `defense_supplier_db_test`.
   Then set `DB_USER=dsdb_app` and that password in `.env`, and run `python etl/check_db.py` (no `--create`).
3. If neither works, ask in the team chat; resetting the root password takes a few more steps.

---

## 6. Get the real data (optional for now; needed for ETL work)

The raw data is too big for Git, so it lives on the GitHub Release **`data-2026-11-18`**:
https://github.com/SijingDeng24/defense-supplier-db/releases/tag/data-2026-11-18

1. Sign in to GitHub in your browser and download, from **Assets**: `usaspending_ne_dod_fy22-26.zip`, `naics_2022_codes_2_6_digit.xlsx`, `naics_2022_descriptions.xlsx`. (Ignore the automatic "Source code" files.)
2. Move them into the repo and unzip:
   ```bash
   mv ~/Downloads/usaspending_ne_dod_fy22-26.zip ~/Downloads/naics_2022_*.xlsx data/raw/
   unzip data/raw/usaspending_ne_dod_fy22-26.zip -d data/raw/usaspending_ne_dod_fy22-26
   ```
   🪟 Move the files into `data\raw\` in File Explorer, then right-click the zip → **Extract All** into `data\raw\usaspending_ne_dod_fy22-26`.
3. Check it worked (takes a minute or two):
   ```bash
   python etl/explore_usaspending.py
   ```
   The table at the top should match section 5 of [`2026-11-18_scope_and_data.md`](2026-11-18_scope_and_data.md).

`data/raw/` is gitignored. `git status` should **not** list these files.

---

## 7. Daily workflow (Git)

`main` is protected: changes go through a pull request with one approval.

```bash
git checkout main
git pull
git checkout -b short-task-name      # e.g. etl-naics, schema-tables
# ...work, then:
git status                            # check: no .env, no data/raw files
git add <files>
git commit -m "Clear message"
git push -u origin short-task-name
```

Then open a pull request on GitHub, link the issue (`Closes #11`), and ask a teammate to review.

---

## Checklist

- [ ] Accepted the GitHub invite and cloned the repo
- [ ] `.env` created and saved; `git check-ignore -v .env` prints a line
- [ ] `.venv` created; `pip install -r requirements.txt` finished
- [ ] `python etl/check_db.py --create` printed "Connected to MySQL"
- [ ] (ETL people) Data downloaded and `python etl/explore_usaspending.py` runs

When all boxes are ticked, comment "setup done" on issue #8.
