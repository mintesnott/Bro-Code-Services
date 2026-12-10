# Bro Code 5G – Sales Automation Platform

A centralized sales automation and digital commerce platform built to manage digital products, customer orders, payment verification, subscriptions, rewards, and business operations.

Bro Code 5G brings customer interactions, payment processing, order management, and administrative operations together in one integrated system.

---

## Overview

Bro Code 5G is designed to simplify and automate the end-to-end sales process for digital products.

The platform provides a unified backend that connects a Telegram customer bot, an administrative dashboard, and an Android SMS listener. It supports automated payment verification, wallet management, reward campaigns, referral programs, and order fulfillment.

The system follows a **modular monolith architecture**, keeping business logic centralized while allowing individual applications to run independently and communicate through the backend API.

---

## Applications

| Application | Technology | Responsibility |
|---|---|---|
| Backend API | Python, FastAPI | Business logic, authentication, order processing, payment verification, and data management |
| Telegram Bot | Python, aiogram | Customer interaction, product discovery, orders, payments, and wallet operations |
| Admin Dashboard | React, TypeScript, Vite | Administrative operations, order management, financial oversight, and reporting |
| Android Listener | Kotlin | Payment SMS collection and secure delivery of transaction evidence |

---

## Key Features

### Sales and Order Management
- Digital product catalog and inventory management.
- Customer order creation and processing.
- Order status tracking and fulfillment.
- Administrative order assignment and management.

### Payment Automation
- Integration with Ethiopian payment channels.
- Automated payment verification using transaction evidence.
- Android SMS-based transaction monitoring.
- Customer-submitted payment references and receipt evidence.
- Payment reconciliation and exception handling.

### Wallet Management
- Customer wallet balances and transaction history.
- Wallet deposits and payment processing.
- Transaction tracking and administrative wallet management.

### Rewards and Campaigns
- Reward codes and promotional discounts.
- Referral programs and milestone rewards.
- Campaign budget management.
- Lucky draw campaigns and reward claims.

### Administration and Reporting
- Role-based administrative access.
- Order and payment oversight.
- Financial summaries and reports.
- Customer and business activity monitoring.

---

## Technology Stack

### Backend
- Python
- FastAPI
- SQLAlchemy
- Alembic
- PostgreSQL
- Redis

### Telegram Bot
- Python
- aiogram

### Admin Dashboard
- React
- TypeScript
- Vite

### Android Application
- Kotlin

### Infrastructure and Development
- Docker
- Docker Compose
- PostgreSQL
- Redis

---

## Architecture

Bro Code 5G uses a **modular monolith architecture**.

The backend serves as the central application layer, coordinating business operations and exposing API endpoints to the other applications.

```text
                 ┌──────────────────────┐
                 │     Admin Dashboard  │
                 │   React + TypeScript │
                 └──────────┬───────────┘
                            │
                            │
┌──────────────────┐        │        ┌──────────────────┐
│  Telegram Bot    │        │        │ Android Listener │
│  Python/aiogram  │        │        │     Kotlin       │
└────────┬─────────┘        │        └────────┬─────────┘
         │                  │                 │
         └──────────────────┼─────────────────┘
                            │
                    ┌───────▼────────┐
                    │   Backend API  │
                    │    FastAPI     │
                    └───────┬────────┘
                            │
                  ┌─────────┴─────────┐
                  │                   │
           ┌──────▼──────┐     ┌──────▼──────┐
           │ PostgreSQL  │     │    Redis    │
           │  Database   │     │    Cache    │
           └─────────────┘     └─────────────┘
```

All applications communicate through the backend API, keeping business rules and data operations centralized.

---

## Infrastructure

The development environment uses Docker and Docker Compose to manage supporting services.

| Service | Purpose |
|---|---|
| PostgreSQL | Persistent application data |
| Redis | Caching and supporting background operations |
| Docker | Application infrastructure |
| Docker Compose | Local service orchestration |

---

## Repository Structure

Bro-Code-5G/
├── apps/
│   ├── backend/       # FastAPI backend
│   ├── bot/           # Telegram customer bot
│   ├── frontend/      # React admin dashboard
│   └── android/       # Android SMS listener
├── infrastructure/    # Infrastructure configuration
├── docs/              # Project documentation
├── backups/           # Project backups
├── docker-compose.yml
└── README.md

---

## Development Status

**Status: Under Active Development**

Bro Code 5G is actively being developed, with ongoing improvements to payment automation, transaction reconciliation, sales workflows, reward management, administrative tools, and customer experience.

Features and implementation details may evolve as development progresses.

---

## Project Goals

- Automate digital product sales and fulfillment.
- Reduce manual payment verification.
- Centralize customer and business operations.
- Improve transaction accuracy and accountability.
- Provide a scalable foundation for future business expansion.
