# Stock Price Prediction

A full-stack web application that predicts tomorrow's stock price using deep learning and real-time market sentiment analysis.

## Overview

This application combines an **LSTM neural network** trained on 10 years of historical data with **market sentiment signals** to generate more informed stock price predictions. Rather than relying solely on historical patterns, the system adjusts predictions based on current market conditions.

Predictions show **EST dates** for both the latest close and the forecast day, and explain **which news headlines** are driving bullish or bearish sentiment. News is **refreshed on every “See Prediction” click** (newest first, with publish times).

## Screenshot

Dashboard output for **AMD** (sentiment-adjusted LSTM prediction, news drivers, CNN Fear & Greed, charts, and model evaluation):

![AMD prediction dashboard](amd-entire-output.png)

## Features

- **LSTM-Based Predictions** — Uses the previous 100 days of prices to predict the next day's closing price
- **Sentiment-Adjusted Forecasts** — Integrates RSI, trading volume, news sentiment (VADER), and CNN stock Fear & Greed
- **Live News Drivers** — On each prediction click, fetches fresh Yahoo headlines (cache-busted), ranks ticker-relevant stories newest-first, and splits bullish vs bearish with short “why” reasons and publish times (ET)
- **EST Dating** — Shows last-close and prediction dates in US Eastern time
- **Interactive Dashboard** — Price history, 100/200 DMA, prediction charts, and evaluation metrics
- **User Authentication** — JWT login with automatic token refresh
- **Model Evaluation** — MAPE, directional accuracy, R², and skill score vs a naive baseline

## Tech Stack

| Layer | Technologies | Role in this project |
|-------|-------------|----------------------|
| **Frontend** | React, Vite, Bootstrap, Axios | UI, routing, auth state, API calls |
| **Backend** | Django REST Framework, SimpleJWT | REST API, JWT auth, prediction endpoint |
| **ML** | Keras / TensorFlow, scikit-learn | Load LSTM model; scale features; evaluate |
| **Data** | pandas, NumPy, yfinance | Fetch & prepare OHLCV history |
| **News** | Yahoo Finance Search API | Fresh headlines each click (Search fallback when Ticker.news is down) |
| **Sentiment** | VADER, CNN Fear & Greed API | Score headlines; US stock-market fear/greed |
| **Charts** | Matplotlib | Generate base64 plot images for the UI |

## Architecture

How the major pieces fit together:

```mermaid
flowchart TB
  subgraph Frontend["Frontend (React + Vite)"]
    UI[Dashboard / Login / Register]
    AX[Axios + JWT interceptors]
    UI --> AX
  end

  subgraph Backend["Backend (Django REST Framework)"]
    AUTH[SimpleJWT Auth]
    API["/api/v1/predict/"]
    SENT[sentiment.py]
    VIEW[api/views.py]
    API --> VIEW
    VIEW --> SENT
    AUTH -.-> API
  end

  subgraph External["External data"]
    YF[yfinance price history]
    YN[Yahoo Search news API]
    CNN[CNN Fear & Greed API]
  end

  subgraph ML["ML pipeline"]
    KERAS[stock_prediction_model.keras]
    SK[MinMaxScaler]
    MPL[Matplotlib plots]
  end

  AX -->|JSON + Bearer token| AUTH
  AX -->|POST ticker| API
  VIEW --> YF
  SENT --> YN
  SENT --> CNN
  VIEW --> SK
  VIEW --> KERAS
  VIEW --> MPL
  VIEW -->|prediction + plots + sentiment| AX
```

## Prediction flow

What happens when you click **See Prediction**:

```mermaid
sequenceDiagram
  participant User
  participant React as React Dashboard
  participant DRF as Django /predict/
  participant YF as yfinance
  participant LSTM as Keras LSTM
  participant Sent as Sentiment module

  User->>React: Enter ticker (e.g. AMD)
  React->>DRF: POST /api/v1/predict/ + JWT
  DRF->>YF: history(period="10y")
  YF-->>DRF: OHLCV dataframe
  DRF->>DRF: Build 100/200 DMA + plots
  DRF->>LSTM: 100-day sequences → next-day price
  LSTM-->>DRF: base_prediction
  DRF->>Sent: RSI, volume, news, CNN F&G
  Sent->>Sent: Fresh Yahoo Search news (cache-bust each click)
  Sent-->>DRF: newest bullish/bearish headlines + scores + publish times
  DRF->>DRF: Adjust prediction if LSTM vs sentiment conflict
  DRF-->>React: price, dates (EST), plots, summary, news
  React-->>User: Dashboard output
```

## Feature map — what each technology does

```mermaid
flowchart LR
  subgraph Auth
    A1[React forms] --> A2[DRF Register / Token]
    A2 --> A3[SimpleJWT access + refresh]
    A3 --> A4[Axios attaches Bearer token]
  end

  subgraph Predict
    P1[yfinance] --> P2[pandas Close/Volume]
    P2 --> P3[scikit-learn MinMaxScaler]
    P3 --> P4[Keras LSTM .keras file]
    P4 --> P5[base tomorrow price]
  end

  subgraph Sentiment
    S1[RSI from closes] --> S5[overall score]
    S2[Volume ratio] --> S5
    S3[Fresh Yahoo news + VADER] --> S5
    S4[CNN Fear & Greed] --> S5
    S5 --> S6[adjust LSTM if conflict]
  end

  subgraph Present
    U1[Matplotlib → base64 PNGs]
    U2[EST today / tomorrow dates]
    U3[Bullish / bearish news + publish times]
    U4[MAPE / direction / skill metrics]
  end

  P5 --> S6
  S6 --> U2
  S3 --> U3
  P2 --> U1
  P4 --> U4
```

## How It Works

1. **Data collection** — Fetches up to 10 years of historical stock data via yfinance  
2. **LSTM prediction** — Model uses 100-day sequences to predict next-day close  
3. **Sentiment analysis** — RSI, volume, CNN stock Fear & Greed, and **fresh** Yahoo Search news scored with VADER  
4. **News drivers** — Each click re-fetches headlines (cache-busted), sorts newest first, and splits bullish vs bearish with “why” reasons and publish times (ET)  
5. **Conflict resolution** — When LSTM and sentiment disagree (or the move is large), the forecast is adjusted conservatively  
6. **Evaluation** — Walk-forward metrics vs a naive baseline (yesterday’s price)  
7. **Presentation** — Charts, EST dates, and a written “Why this prediction?” summary

## Model Details

- **Architecture**: LSTM neural network (`backend-drf/stock_prediction_model.keras`)
- **Input**: 100-day price sequences (normalized with MinMaxScaler)
- **Training split**: 70% training / 30% testing (chronological)
- **Evaluation**: Walk-forward 1-day-ahead predictions on a recent window

## Project layout

```
stock-prediction/
├── frontend-react/          # React + Vite UI
│   └── src/components/      # Login, Register, Dashboard, Auth
├── backend-drf/             # Django REST API
│   ├── api/views.py         # Prediction pipeline
│   ├── api/sentiment.py     # RSI, volume, news, Fear & Greed
│   ├── accounts/            # Registration + protected check
│   └── stock_prediction_model.keras
└── Resources/               # Notebooks / sample CSVs (offline)
```

## Getting Started

### Backend
```bash
cd backend-drf
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
# Create a .env with SECRET_KEY and DEBUG=True (see python-decouple)
python manage.py migrate
python manage.py runserver
```

### Frontend
```bash
cd frontend-react
npm install
# Optional: VITE_API_URL=http://127.0.0.1:8000/api/v1/
npm run dev
```

Open the Vite URL (usually `http://127.0.0.1:5173`), register/login, then enter a ticker on the dashboard.

> **Note:** Newly listed tickers with little history may not have enough data for the 100-day LSTM window and 200-day moving averages.

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/register/` | POST | User registration |
| `/api/v1/token/` | POST | Obtain JWT tokens |
| `/api/v1/token/refresh/` | POST | Refresh access token |
| `/api/v1/predict/` | POST | Get stock prediction (`{ "ticker": "AMD" }`) |
| `/api/v1/protected/` | GET | Auth verification |

## Disclaimer

This application is for educational purposes only. Stock predictions are inherently uncertain and should not be used as the sole basis for investment decisions.
