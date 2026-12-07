# Dar Al-Oud online store

Starter code for the **Manara Cloud Computing Hackathon** challenge *Dar Al-Oud Store Cloud Migration*.

*Dar Al-Oud* is a fictional family shop near Al-Masjid an-Nabawi in Madinah that sells oud, perfume and dates. This repo is its online store: customers browse products, add them to a cart and place an order, with payment collected on delivery. Your challenge is to move this store from the shop's office PC to AWS. The full challenge, requirements and judging are in the hackathon brief shared by your organizers.

You may change how the store is configured and deployed, but not rewrite the store itself.

> The business, its figures and its customers are fictional. Product photos are simple illustrations.

## How it runs today

Everything runs on one desktop PC in the back office:

| Part | Where it lives today |
| --- | --- |
| Store app (this repo) | Started by Khalid with `python app.py` |
| MySQL 8 database (`store`) | Installed on the same PC |
| Product photos (`images/`) | A folder on the PC's disk |
| Backups | `mysqldump` copied to a USB drive, weekly |

## What's in this repo

```
app.py              The Flask store (all routes)
templates/          HTML pages
static/style.css    Styling
images/             30 product photos (600x600 JPEG)
store.sql           Database export: 30 products, 60 past orders
load_data.py        Loads store.sql into a new, empty database
requirements.txt    Python packages
.env.example        Every setting the app reads
docker-compose.yml  Optional: a local MySQL for development
```

## Run it locally

Requirements: Python 3.10 or newer, and MySQL 8 (or Docker to run one).

1. Create your settings file. Copy `.env.example` to `.env` and edit it if needed. The defaults already match the Docker database below. The app and `load_data.py` read `.env` automatically.

   ```bash
   cp .env.example .env                 # Windows PowerShell: Copy-Item .env.example .env
   ```

2. Start a database with the store data loaded. With Docker:

   ```bash
   docker compose up -d
   docker compose logs -f db            # wait for the second "ready for connections", then Ctrl+C
   ```

   The first start takes about 30 seconds while `store.sql` loads. Without Docker, create an empty database and a user on your MySQL server, then load the data (see the next section).

3. Install the Python packages.

   Linux and macOS:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   Windows PowerShell:

   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. Start the store:

   ```bash
   python app.py                                   # development server (any OS)
   gunicorn -w 2 -b 0.0.0.0:8000 app:app           # production server (Linux/macOS only)
   ```

5. Open http://localhost:8000

## Troubleshooting

**The store shows "We'll be right back".** The app is running but can't reach the database. The terminal shows the reason in a `Database unavailable:` line:

| Error code | Usual cause | Fix |
| --- | --- | --- |
| `2003` Can't connect | The database isn't running yet, or Docker isn't running | Check `docker compose ps` and wait for the second "ready for connections" in `docker compose logs db` |
| `1045` Access denied, or `1049` Unknown database | Another MySQL installed on your machine is using the same port, so the app reaches that one | Set `DB_PORT=3307` (or another free port) in `.env`, then `docker compose down -v` and `docker compose up -d` |

**`docker compose up` fails with "Ports are not available" or "bind: An attempt was made to access a socket in a way forbidden by its access permissions".** On Windows, Hyper-V/WSL reserves some port ranges. List them with `netsh interface ipv4 show excludedportrange protocol=tcp`, set `DB_PORT` in `.env` to a port outside those ranges (for example `13306`), and run `docker compose up -d` again.

**`docker compose` says "no configuration file provided".** Run it from the repo folder, where `docker-compose.yml` is.

**Windows: `python3` opens the Microsoft Store or says "Python was not found".** Use `py` or `python` instead. If neither works, install Python 3.10 or newer (for example `winget install Python.Python.3.12`) and reopen the terminal.

**Windows: "running scripts is disabled on this system" when activating `.venv`.** Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.

**Starting again with a fresh database.** `docker compose down -v` deletes the local database. The next `docker compose up -d` reloads `store.sql`.

## Loading the data into a new database

`store.sql` drops and recreates the store tables, so load it **once**, into an empty database. Use either the `mysql` command:

```bash
mysql -u <user> -p store < store.sql
```

Windows PowerShell doesn't support `<`, so use this instead (it also keeps the Arabic product names intact):

```powershell
mysql -u <user> -p --default-character-set=utf8mb4 store -e "source store.sql"
```

or the included Python loader, which reads the same settings as the app and works the same on every OS. Use a database user that can create tables:

```bash
python load_data.py --yes
```

## Settings

The app reads all settings from environment variables, so it can run anywhere without code changes. It also loads a `.env` file from the repo folder if there is one. Variables already set in the environment take priority over `.env`.

| Variable | Default | What it does |
| --- | --- | --- |
| `DB_HOST` | `localhost` | MySQL server address |
| `DB_PORT` | `3306` | MySQL port. `docker compose` also publishes the local database on this port |
| `DB_USER` | `store` | MySQL user |
| `DB_PASSWORD` | (empty) | MySQL password |
| `DB_NAME` | `store` | Database name |
| `DB_SSL_CA` | (empty) | Path to a CA certificate file. The connection is encrypted whenever the database supports TLS; set this to also verify the database server's certificate |
| `IMAGE_BASE_URL` | `/images` | Base URL for product photos. The default serves them from the local `images/` folder |
| `IMAGE_DIR` | `./images` | Folder used when photos are served locally |
| `SECRET_KEY` | random at startup | Signs the cart cookie. Must be set, and identical everywhere the store runs, or carts get lost |
| `ADMIN_PASSWORD` | (empty) | Enables `/admin/orders`. Empty means the page is switched off |
| `PORT` | `8000` | Port for the development server |

The store needs only `SELECT`, `INSERT`, `UPDATE` and `DELETE` on the `store` database. Creating tables (loading the data) needs more.

## Pages

| URL | Purpose |
| --- | --- |
| `/` | Product catalog, filter by category |
| `/product/<id>` | Product details and "Add to cart" |
| `/cart` | Cart |
| `/checkout` | Customer details and "Place order" |
| `/order/<id>` | Order confirmation (only for the customer who placed it) |
| `/lang/<code>` | Chooses the language for product descriptions, such as `id` or `tr` |
| `/admin/orders` | Latest 50 orders and total revenue (password protected) |
| `/health` | Returns `{"status": "ok"}` if the app is running. Does not check the database |
| `/images/<file>` | Product photos, when served locally |

The footer of every page shows which server answered the request.

## Database

Four tables, all InnoDB with `utf8mb4`:

- `products`: catalog, price in SAR and stock
- `orders`: one row per order. `status` is `pending` for new orders (payment is collected on delivery), then `shipped` and `delivered`
- `order_items`: the products in each order
- `product_descriptions`: optional product descriptions in other languages (empty to start)

Placing an order reduces stock and writes the order in a single transaction. If the database cannot be reached, customers see a "We'll be right back" page (HTTP 503) instead of an error.

## Product descriptions in other languages

Many customers order from abroad. The store can show each product's description in the customer's language, with no code change: add rows to `product_descriptions`.

| Column | Type | Example |
| --- | --- | --- |
| `product_id` | INT, the product's `id` | `16` |
| `lang` | Language code | `id`, `tr`, `ur`, `ar`, `ms`, `bn`, `fr` |
| `description` | Text | `Kurma Ajwa lembut dan gelap dari kebun di Madinah.` |

```sql
INSERT INTO product_descriptions (product_id, lang, description)
VALUES (16, 'id', 'Kurma Ajwa lembut dan gelap dari kebun di Madinah.');
```

As soon as the table has rows, product pages show a language switcher with English plus every language that has at least one description. A product without a description in the chosen language falls back to English. While the table is empty, nothing changes.
