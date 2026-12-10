# Dar Al Oud — Cloud Migration, GenAI & Load Testing on AWS

![AWS](https://img.shields.io/badge/AWS-FF9900?style=for-the-badge&logo=amazonaws&logoColor=white)
![CloudFormation](https://img.shields.io/badge/CloudFormation-IaC-FF4F8B?style=for-the-badge&logo=amazonaws&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?style=for-the-badge&logo=flask&logoColor=white)
![Amazon Bedrock](https://img.shields.io/badge/Amazon_Bedrock-232F3E?style=for-the-badge&logo=amazonaws&logoColor=white)
![MySQL Multi-AZ](https://img.shields.io/badge/MySQL_Multi--AZ-4479A1?style=for-the-badge&logo=mysql&logoColor=white)

> **TL;DR** — Migrated the *Dar Al Oud* store (oud, perfumes & dates near the Prophet's Mosque, Madinah) from a fragile single-server setup to a **highly available, serverless-assisted architecture on AWS**, layered with a **responsible GenAI gift advisor** (Amazon Bedrock + Guardrails) and a purpose-built **load & performance testing tool**. Built end-to-end in ~48 hours.

---

## ملخص عربي (Arabic Summary)

نقل فريق **«فتح مبين»** متجر **«دار العود»** — المتخصّص في العود والعطور والتمور قرب المسجد النبوي — من خادم واحد هشّ إلى بنية سحابية **عالية التوفر على AWS** دون المساس بكود المتجر الأصلي، مع **مستشار هدايا ذكي** مبني على **Amazon Bedrock (Nova Lite)** ومحمي بطبقات **Bedrock Guardrails** والالتزام بأنظمة حماية البيانات (PDPL). البنية كلها معرفة كرمز (Infrastructure as Code) عبر **CloudFormation** (~60 مورداً)، وتشمل **CloudFront + HTTPS** و**موازن تحميل (ALB)** و**Auto Scaling (2–6)** و**RDS MySQL Multi-AZ** في شبكة معزولة **بدون أي وصول SSH عام**. كما بنى الفريق **أداة اختبار أداء** خفيفة (Python قياسية + واجهة ويب حديثة) لقياس الثبات والذروة والتوسّع، مع قفل أمان يحمي ميزانية Bedrock. نُفّذ المشروع ضمن **هاكاثون منارة للحوسبة السحابية** — المدينة المنوّرة، ديسمبر 2026.

---

## 🏆 Hackathon Context

Built during the **Manara AWS Hackathon** — Almadinah Almunawwarah (Madinah), **December 2026** — organized and supported by:

| | |
|---|---|
| 🚀 **Manara** (منارة) | Lead organizer |
| 🏛️ **Ministry of Communications & Information Technology (MCIT)** | وزارة الاتصالات وتقنية المعلومات |
| 🕌 **Almadinah Almunawarah Chamber** | غرفة المدينة المنوّرة |
| 🎓 **University of Prince Mugrin (UPM)** | جامعة الأمير مقرن بن عبدالعزيز |
| ☁️ **Amazon Web Services (AWS)** | Cloud platform partner |

**Team — فريق فتح مبين (Fath Mubeen):** Yasser (ياسر) · Rital (ريتال) · Abdulrahman (عبدالرحمن)

---

## 🎯 Problem

*Dar Al Oud* is a physical store steps from the Prophet's Mosque. Its online presence ran on a **single fragile server**: no redundancy, no auto-scaling, no failover, and no AI-assisted shopping experience. The brief: modernize it into a **production-grade, highly available** cloud platform — **without rewriting the original storefront code** — and add a smart, *responsible* gift advisor.

## 💡 Solution

A three-part delivery, fully documented in this repository:

1. **Cloud migration & infrastructure** — a complete AWS environment defined as code.
2. **Responsible GenAI layer** — a gift advisor grounded in a curated catalog, guarded by Bedrock Guardrails.
3. **Observability & validation** — a custom load-testing tool that proves availability and scaling under pressure.

---

## 🏗️ Architecture

![AWS Architecture](docs/architecture.png)

The entire environment is defined in a single **AWS CloudFormation template** (`infra/cloudformation.yaml`, ~60 resources) — fully reproducible, versioned, and tear-down-able (`teardown.ps1`).

### Engineering decisions

| Concern | Decision | Why |
|---|---|---|
| **IaC** | CloudFormation (~60 resources) | One template = reproducible, auditable, disposable environments |
| **Edge & HTTPS** | CloudFront + `redirect-to-https` | TLS everywhere, no plain-HTTP exposure |
| **Load balancing** | Application Load Balancer (ALB) | Layer-7 routing of `/ai/` to the assistant, `/` to the store |
| **Compute** | EC2 **Auto Scaling 2–6** (`t3.micro`) | Scale with Ramadan/peak demand, survive instance loss |
| **Database** | **RDS MySQL Multi-AZ** (`db.t3.micro`) | Automatic failover across Availability Zones |
| **Network isolation** | Private subnets + VPC endpoints, **no public SSH** | Zero exposed management surface |
| **Secrets** | IAM roles + **SSM Parameter Store** / Secrets Manager | No credentials baked into code or user-data |
| **Cost guardrails** | AWS Budgets + CloudWatch alarms + SNS | Fail-safe alerting on spend & CPU |

> 💡 **Region note:** the hackathon sandbox ran in `us-east-1`; the same template is production-ready for `me-south-1` to satisfy Saudi data-residency requirements (see the pitch deck).

---

## 🤖 Generative AI Layer (Amazon Bedrock)

The floating **"Choose your gift"** widget on the storefront is a responsible GenAI assistant:

- **Model:** `amazon.nova-lite-v1:0` (Amazon Nova Lite) via `boto3` Bedrock runtime.
- **Guardrails:** `Bedrock::Guardrail` (created and versioned by CloudFormation) plus a local keyword filter — out-of-scope topics are politely declined.
- **Grounded catalog:** recommendations are restricted to the store's **30 real products** (`ai_assistant/catalog_30.json`) — no hallucinated inventory.
- **4 languages:** Arabic (RTL) · English · Indonesian · Turkish, with elegant localized dedications per recipient & occasion.
- **Compliance:** designed around **PDPL (Saudi Personal Data Protection Law)** — minimal data collection, no persistent user profiling.

The assistant is deployable both as a **Flask app on EC2** (`ai_assistant/app.py`) and as an **AWS Lambda function** (`ai_assistant/lambda_handler.py`).

---

## 🧪 Load & Performance Testing Tool (`load_test_tool/`)

A **lightweight desktop tool** — pure-stdlib Python engine (`http.server` + `urllib`) driving a **modern HTML5/CSS3/JS web UI** that opens as a standalone app window.

**Two independent modes:**

| Mode | Requests | Duration | Recommended rate |
|---|---|---|---|
| **Soak / Stability (الثبات)** | 100 – 1,000 | 15 s – 45 s | ~24 req/s |
| **Peak & Scale (الذروة والتوسّع)** | 1,500 – 10,000 | 45 s – 180 s | ~55 req/s |

**Key features**

- 🔒 **Bedrock budget lock** — any URL containing `/ai`, `recommend`, or `bedrock` is silently rejected, so a test can never burn AI spend.
- 🧊 **Cache-bypass verification** — every request appends a unique `?_load=<uuid>` so it reaches the origin (not CloudFront's cache), letting you observe real latency in **CloudWatch**.
- 📊 Live metrics: success rate, latency (avg/min/max), cache `hit/miss`, per-second throughput.
- 🫀 **Heartbeat auto-shutdown** — the server exits cleanly when the window closes, leaving no dangling processes.

**Run locally**

```powershell
cd load_test_tool
py load_test_app.py
# or double-click run_load_test.bat
```

> No third-party dependencies required — pure Python standard library.

---

## ⚠️ Live Deployment Note

The architecture **was deployed and tested live on AWS during the hackathon** (see `TEST_REPORT.md` for the full 5/5 verification, HTTPS checks and load results). The live CloudFront URL is:

```
https://dvx00jqo594ek.cloudfront.net
```

Because hackathon cloud environments are **temporary**, this URL may be offline by the time you read this. The full deployment (architecture, resources, results) is preserved in **`docs/Dar_Al_Oud_Pitch_Deck.pdf`** and the infrastructure-as-code in `infra/cloudformation.yaml`, so the system can be reproduced in minutes.

---

## 📁 Repository Structure

```
dar-al-oud-aws-fath-mubeen/
├── README.md                        ← you are here
├── TEST_REPORT.md                   ← live verification & load results
├── .gitignore
├── docs/
│   ├── Dar_Al_Oud_Pitch_Deck.pdf    ← hackathon pitch deck
│   └── architecture.png             ← AWS architecture diagram
├── infra/
│   ├── cloudformation.yaml          ← ~60-resource IaC template
│   ├── deploy_all.ps1               ← one-command deploy
│   └── teardown.ps1                 ← clean teardown
├── dar-al-oud-store/                ← Flask storefront (migrated, untouched logic)
│   ├── app.py · load_data.py · store.sql
│   ├── templates/ · static/ · images/   (30 products)
│   ├── requirements.txt · docker-compose.yml · .env.example
├── ai_assistant/                    ← GenAI gift advisor (Bedrock Nova Lite)
│   ├── app.py · lambda_handler.py
│   ├── catalog_30.json              ← grounded 30-product catalog
│   └── static/widget.js
├── load_test_tool/                  ← load & performance testing tool
│   ├── load_test_app.py · verify_aws.py
│   ├── web/  (index.html · style.css · app.js)
│   ├── run_load_test.bat · requirements.txt
└── demo_scripts/                    ← hackathon live-demo scripts
    ├── 1_test_ramadan_load_10x.ps1
    ├── 2_test_failover_kill_ec2.ps1
    ├── 3_check_aws_cost.ps1
    └── config.env.example
```

---

## 🚀 Getting Started

### 1. Storefront (local)

```powershell
cd dar-al-oud-store
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
py load_data.py      # seed the catalog into MySQL
py app.py            # Flask on http://127.0.0.1:5000
```

### 2. Gift advisor (local, no AWS needed)

```powershell
cd ai_assistant
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
py app.py            # Flask on http://127.0.0.1:5001
```

### 3. Deploy to AWS (IaC)

```powershell
cd infra
# configure demo_scripts/config.env first (see config.env.example)
.\deploy_all.ps1
```

---

## 🧭 Tech Stack

**Cloud:** AWS CloudFormation · EC2 Auto Scaling · ALB · CloudFront · RDS MySQL Multi-AZ · S3 · Lambda · VPC · SSM Parameter Store · CloudWatch · AWS Budgets · SNS · Amazon Bedrock (Nova Lite + Guardrails)

**Languages & frameworks:** Python 3 · Flask · Gunicorn · Nginx · PyMySQL · boto3 · vanilla JS (RTL widget)

**Tooling:** PowerShell deploy scripts · custom load-testing tool (stdlib-only)

---

<p align="center">
  <sub>Built with ❤️ by <b>Fath Mubeen</b> (فتح مبين) — Manara AWS Hackathon · Madinah · December 2026</sub>
</p>
