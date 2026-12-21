# GAStoKITA

**An Integrated Point-of-Sale and Business Intelligence System for U-Fuel Station Operations**

GAStoKITA is an integrated Point-of-Sale (POS), Operational Monitoring, and Business Intelligence system developed for **U-Fuel Station**, located in Brgy. Real, Calatagan, Batangas, Philippines.

The system aims to streamline daily gas station operations by providing digital sales processing, estimated fuel inventory monitoring, employee attendance management, and business performance analytics in one integrated application.

Designed for both desktop and mobile use, GAStoKITA provides station administrators and cashiers with tools to manage transactions, monitor operational activities, and make data-informed business decisions.

## Key Features

### 1. Point-of-Sale (POS)
- Supports fuel and non-fuel product transactions.
- Automatically calculates fuel quantities and transaction amounts.
- Supports cash, GCash, and split payments.
- Calculates payment balances and change.
- Generates transaction receipts through ESC/POS-compatible receipt printers.
- Maintains sales history and transaction records.

### 2. Fuel Inventory Monitoring
- Tracks estimated fuel inventory based on recorded sales and deliveries.
- Supports fuel restocking and authorized inventory adjustments.
- Provides dipstick-based fuel inventory reconciliation using tank conversion tables.
- Implements FIFO (First-In, First-Out) costing for inventory valuation.
- Displays estimated fuel availability and low-stock warnings.

### 3. Employee Attendance Management
- QR-based attendance recording for Pump Attendants.
- Automatically records clock-in information through a registered browser session.
- Identifies unfinished attendance records.
- Provides administrative attendance monitoring and manual clock-out management.

### 4. Operational Monitoring Dashboard
- Displays important operational information, including sales and estimated fuel inventory.
- Provides low-stock notifications.
- Helps administrators monitor daily station activities.

### 5. Business Intelligence Dashboard
- Presents sales performance and business analytics.
- Provides fuel and product demand analysis.
- Displays profit margin information across selectable reporting periods.
- Includes visualizations to help administrators understand business performance and trends.

### 6. AI-Assisted Business Performance Reports
- Integrates Google Gemini API for AI-assisted business analysis.
- Generates business performance interpretations and recommendations based on recorded system data.
- Supports selectable reporting periods: 7, 30, 90, and 365 days.
- Generates downloadable PDF reports.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend Framework | Flet |
| Backend Framework | FastAPI |
| Database | SQLite |
| AI Integration | Google Gemini API |
| Payment Processing | PayMongo Sandbox Authorization Flow |
| Receipt Printing | ESC/POS |
| Deployment | Local Network Deployment |

## System Architecture

GAStoKITA follows a client-server architecture within a local network.

- **Admin Desktop Application** – Manages station operations, inventory, employee records, expenses, system settings, and business analytics.
- **Cashier Application** – Handles sales transactions, payments, and receipt generation. Available on desktop and mobile.
- **Pump Attendant Mobile Application** – Provides QR-based employee attendance recording.
- **FastAPI Backend** – Processes application requests and handles communication between client applications and the database.
- **SQLite Database** – Stores transaction records, inventory information, employee data, attendance records, and other operational data.

The Admin desktop serves as the backend host, allowing authorized client devices connected to the same local network to access the system.

## Inventory Calculation

Fuel inventory monitoring uses a transaction-based estimation approach rather than direct physical tank sensors.

The system calculates estimated fuel stock using:

`Estimated Stock = Opening Stock + Deliveries - Recorded Sales ± Authorized Adjustments`

Physical fuel measurements can be reconciled using dipstick readings and the corresponding tank conversion tables.

## Project Information

**Project:** GAStoKITA  
**Client:** U-Fuel Station  
**Institution:** Batangas State University – The National Engineering University, Balayan Campus  
**Program:** Bachelor of Science in Information Technology

GAStoKITA was developed as an academic capstone project to demonstrate the integration of point-of-sale operations, inventory monitoring, business intelligence, and AI-assisted reporting in a practical gas station management system.