# Sri Anandha Jewellers — South Indian Wedding Jewellery Online

A full-stack, responsive South Indian bridal jewellery e-commerce web application built with **Python Flask**, **Bootstrap 5**, **Amazon DynamoDB** (`boto3`), **Gunicorn**, and **AWS EC2 IAM Instance Role** security.

---

## Features

- **South Indian Bridal Storefront**: Cream, maroon, dark brown, and gold wedding aesthetic with hero showcase, featured jewellery, category spotlights, special wedding collections, and customer benefits.
- **12 Jewellery Categories & Search/Filter**: Temple Jewellery, Gold Necklaces, Bridal Haram, Antique Jewellery, Jhumkas, Bangles, Vaddanam (Waist Belt), Maang Tikka, Bridal Sets, Kasu Mala, Earrings, and Traditional Chains.
- **Customer Accounts**: Registration with email validation, duplicate account prevention, and Werkzeug password hashing (`JewelryUsers`).
- **Wishlist & Shopping Cart**: Persistent DynamoDB wishlist, move-to-cart, quantity controls, INR formatting, and automatic discount calculation.
- **South Indian Jewellery Heritage Quiz**: 10 MCQs covering Temple Jewellery, Haram, Vaddanam, Kasu Mala, Jhumka, Maang Tikka, and Antique Nakshi craft. Scoring **7/10 or more** unlocks **`BRIDE10`** (**10% OFF**), preventing duplicate active coupons.
- **User Dashboard & Demonstration Checkout**: Profile metrics, prominent coupon badge, order history, demo checkout form (no real payment card details collected), atomic stock decrement, cart clearing, and coupon redemption tracking (`JewelryOrders`).
- **Admin Console**: Protected `/admin/login` and `/admin/dashboard` to add/edit/delete jewellery products, update stock, inspect registered customers, and update order statuses.

---

## Project Structure

```text
south_indian_wedding_jewelry/
├── app.py
├── config.py
├── dynamodb.py
├── gunicorn.conf.py
├── iam_policy.json
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── collections.html
│   ├── product_detail.html
│   ├── wishlist.html
│   ├── cart.html
│   ├── quiz.html
│   ├── dashboard.html
│   ├── checkout.html
│   ├── order_success.html
│   ├── admin_login.html
│   ├── admin_dashboard.html
│   ├── 404.html
│   └── 500.html
├── static/
│   ├── css/style.css
│   ├── js/script.js
│   └── images/
└── scripts/
    └── create_tables.py
```

---

## DynamoDB Tables

| Table Name | Partition Key | Attributes Stored |
|---|---|---|
| `JewelryUsers` | `email` (`S`) | `email`, `name`, `password_hash`, `wishlist`, `cart`, `coupon`, `quiz_score`, `created_at` |
| `JewelryProducts` | `product_id` (`S`) | `product_id`, `name`, `category`, `price`, `description`, `image_url`, `stock` |
| `JewelryOrders` | `order_id` (`S`) | `order_id`, `email`, `customer_name`, `phone`, `address`, `items`, `subtotal`, `discount`, `total`, `status`, `created_at` |

---

## AWS IAM Instance Role Setup (Least Privilege)

This application **never** hardcodes AWS access keys or secret keys. On Amazon EC2, `boto3` automatically retrieves temporary credentials from the EC2 Instance Metadata Service (IMDSv2) via the attached IAM Role.

1. Open **AWS Console &rarr; IAM &rarr; Policies &rarr; Create policy** and paste the JSON from [`iam_policy.json`](iam_policy.json):
   - Grants `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem`, `Scan`, `Query`, and `DescribeTable` **only** on `JewelryUsers`, `JewelryProducts`, and `JewelryOrders`.
   - Note: For running `scripts/create_tables.py` the first time, either create the 3 tables in the AWS Console/CLI as an admin or temporarily allow `dynamodb:CreateTable` during initial provisioning, then keep [`iam_policy.json`](iam_policy.json) for runtime.
2. Create an **IAM Role**:
   - Trusted entity type: **AWS service**
   - Use case: **EC2**
   - Attach the `SriAnandhaDynamoDBAccess` policy created above.
   - Name the role e.g. `EC2-SriAnandhaJewellers-Role`.
3. Attach the role to your **EC2 Instance**:
   - Open **EC2 Console &rarr; Instances &rarr; Select your instance &rarr; Actions &rarr; Security &rarr; Modify IAM role**.
   - Select `EC2-SriAnandhaJewellers-Role` and click **Update IAM role**.

---

## Windows 10 Local Setup Guide (PowerShell / CMD)

Run the project locally without VS Code using **Windows PowerShell** or **Command Prompt (CMD)**.

### 1. Open PowerShell in the project folder
```powershell
cd "c:\Users\user\OneDrive\Desktop\PROJECT 1\south_indian_wedding_jewelry"
```

### 2. Create and activate a Python virtual environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(In CMD, activate with `.\.venv\Scripts\activate.bat`. If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or invoke `.\.venv\Scripts\python.exe` directly without activating.)*

### 3. Install required Python packages
```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 4. Create your `.env` file
```powershell
Copy-Item .env.example .env
```
- **For DynamoDB Local (Docker or Java `.jar` on port 8000):**
  Open `.env` in Notepad (`notepad .env`) and set:
  ```ini
  DYNAMODB_ENDPOINT_URL=http://localhost:8000
  ```
  Start DynamoDB Local in a separate terminal (`docker run -p 8000:8000 amazon/dynamodb-local` or `java -Djava.library.path=./DynamoDBLocal_lib -jar DynamoDBLocal.jar -sharedDb`).
- **For AWS Cloud DynamoDB:**
  Keep `DYNAMODB_ENDPOINT_URL=` blank in `.env` and ensure AWS credentials are configured via `aws configure` (or `AWS_PROFILE`).

### 5. Initialize DynamoDB tables and seed the 12 bridal products
```powershell
.\.venv\Scripts\python.exe scripts\create_tables.py
```

### 6. Start the Flask application
```powershell
.\.venv\Scripts\python.exe app.py
```
Open your browser and visit: **http://127.0.0.1:5000**

---

## Security Group Configuration (Amazon EC2)

Configure your EC2 instance Security Group inbound rules:
- **SSH (TCP 22)**: Source = **My IP** (restrict administrative SSH access to your own IP).
- **HTTP (TCP 80)**: Source = `0.0.0.0/0` (if fronted by Nginx reverse proxy).
- **HTTPS (TCP 443)**: Source = `0.0.0.0/0` (recommended with ACM / Let's Encrypt TLS).
- **Custom TCP (8000)**: Only open to `0.0.0.0/0` if testing Gunicorn directly without Nginx; otherwise keep port 8000 internal (`127.0.0.1:8000`) behind Nginx.

---

## Amazon EC2 Deployment Guide (Ubuntu 22.04 / 24.04)

### 1. Install system dependencies
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git
```

### 2. Clone / upload project and create virtual environment
```bash
cd /opt
sudo git clone <your-repo-url> sri-anandha-jewellers
sudo chown -R $USER:$USER /opt/sri-anandha-jewellers
cd /opt/sri-anandha-jewellers/south_indian_wedding_jewelry

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure environment variables
```bash
cp .env.example .env
```
Edit `.env` with a strong `SECRET_KEY`, your `AWS_REGION` (e.g. `ap-south-1`), and strong admin credentials (`ADMIN_EMAIL` and `ADMIN_PASSWORD_HASH` generated with `python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YourStrongPassword'))"`). Leave `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` unset on EC2.

### 4. Provision DynamoDB tables and seed the 12+ bridal products
```bash
python scripts/create_tables.py
```

### 5. Run with Gunicorn (Production)
Test Gunicorn directly:
```bash
gunicorn -c gunicorn.conf.py app:app
```

Create a `systemd` service (`/etc/systemd/system/sri-anandha.service`):
```ini
[Unit]
Description=Sri Anandha Jewellers Gunicorn Service
After=network.target

[Service]
User=ubuntu
Group=www-data
WorkingDirectory=/opt/sri-anandha-jewellers/south_indian_wedding_jewelry
EnvironmentFile=/opt/sri-anandha-jewellers/south_indian_wedding_jewelry/.env
ExecStart=/opt/sri-anandha-jewellers/south_indian_wedding_jewelry/.venv/bin/gunicorn -c gunicorn.conf.py --bind 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable and start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable sri-anandha
sudo systemctl start sri-anandha
sudo systemctl status sri-anandha
```

### 6. Configure Nginx Reverse Proxy (Port 80 &rarr; 127.0.0.1:8000)
Create `/etc/nginx/sites-available/sri-anandha`:
```nginx
server {
    listen 80;
    server_name _;

    location /static/ {
        alias /opt/sri-anandha-jewellers/south_indian_wedding_jewelry/static/;
        expires 7d;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```
Enable and reload Nginx:
```bash
sudo ln -s /etc/nginx/sites-available/sri-anandha /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```
