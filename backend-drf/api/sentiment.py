"""
Market Sentiment Analysis Module

This module provides sentiment analysis from multiple sources:
1. RSI (Relative Strength Index) - Technical indicator
2. Volume Analysis - Trading activity
3. News Sentiment - Using VADER sentiment analysis on stock news
"""

import numpy as np
import requests
from datetime import datetime, timedelta


def calculate_rsi(prices, period=14):
    """
    Calculate the Relative Strength Index (RSI).
    RSI > 70 = Overbought (bearish signal)
    RSI < 30 = Oversold (bullish signal)
    RSI 30-70 = Neutral
    """
    prices = np.array(prices)
    deltas = np.diff(prices)
    
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])
    
    if avg_loss == 0:
        return 100
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    
    return round(rsi, 2)


def analyze_volume(volume_data):
    """
    Analyze trading volume trends.
    Compares recent volume to average volume.
    """
    if len(volume_data) < 20:
        return None, "Insufficient volume data"
    
    recent_volume = np.mean(volume_data[-5:])  # Last 5 days
    avg_volume = np.mean(volume_data[-20:])    # Last 20 days average
    
    volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1
    
    return round(volume_ratio, 2), recent_volume, avg_volume


BULLISH_KEYWORDS = (
    'beat', 'beats', 'surge', 'surges', 'soar', 'soars', 'rally', 'rallies',
    'upgrade', 'upgraded', 'outperform', 'record', 'growth', 'profit',
    'bullish', 'gain', 'gains', 'jump', 'jumps', 'raise', 'raises', 'buy',
    'breakthrough', 'strong', 'boost', 'boosts', 'optimistic', 'expansion',
)
BEARISH_KEYWORDS = (
    'miss', 'misses', 'fall', 'falls', 'drop', 'drops', 'plunge', 'plunges',
    'downgrade', 'downgraded', 'cut', 'cuts', 'lawsuit', 'probe', 'fraud',
    'bearish', 'loss', 'losses', 'weak', 'warning', 'layoff', 'layoffs',
    'decline', 'declines', 'slash', 'slashes', 'sell', 'risk', 'concern',
)


def _extract_article_fields(article):
    """Support both legacy and newer yfinance news shapes."""
    content = article.get('content') if isinstance(article.get('content'), dict) else {}
    title = (
        article.get('title')
        or content.get('title')
        or ''
    ).strip()
    summary = (
        article.get('summary')
        or content.get('summary')
        or content.get('description')
        or ''
    ).strip()
    publisher = (
        article.get('publisher')
        or (content.get('provider') or {}).get('displayName')
        or ''
    )
    link = (
        article.get('link')
        or (content.get('clickThroughUrl') or {}).get('url')
        or (content.get('canonicalUrl') or {}).get('url')
        or ''
    )
    return title, summary, publisher, link


def _headline_reason(title, compound, label):
    """Explain why a headline is treated as bullish/bearish/neutral."""
    lower = title.lower()
    hits_up = [w for w in BULLISH_KEYWORDS if w in lower]
    hits_down = [w for w in BEARISH_KEYWORDS if w in lower]

    if label == 'positive':
        if hits_up:
            return f"Bullish wording ({', '.join(hits_up[:3])}); score {compound:+.2f}"
        return f"Positive headline tone; score {compound:+.2f}"
    if label == 'negative':
        if hits_down:
            return f"Bearish wording ({', '.join(hits_down[:3])}); score {compound:+.2f}"
        return f"Negative headline tone; score {compound:+.2f}"
    if hits_up and hits_down:
        return f"Mixed signals ({', '.join((hits_up + hits_down)[:3])}); score {compound:+.2f}"
    return f"Mostly neutral tone; score {compound:+.2f}"


def _fetch_ticker_news(ticker, count=10):
    """
    Fetch news for a ticker. Yahoo's Ticker.news endpoint is often down/empty,
    so fall back to yfinance Search which still returns articles.
    """
    import yfinance as yf

    news = []
    try:
        news = yf.Ticker(ticker).get_news(count=count) or []
    except Exception:
        news = []

    if news:
        return news

    try:
        search = yf.Search(ticker, news_count=count)
        results = search.news or []
        # Prefer articles that tag this ticker when relatedTickers is present
        tagged = [
            item for item in results
            if ticker.upper() in [t.upper() for t in (item.get('relatedTickers') or [])]
        ]
        return tagged or results
    except Exception:
        return []


def get_news_sentiment(ticker):
    """
    Get news sentiment using yfinance news data.
    Returns average sentiment score and per-headline details with reasons.
    """
    try:
        news = _fetch_ticker_news(ticker, count=10)
        if not news:
            return None, []

        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
            analyzer = SentimentIntensityAnalyzer()
        except ImportError:
            headlines = []
            for article in news[:5]:
                title, _, publisher, link = _extract_article_fields(article)
                if title:
                    headlines.append({
                        'title': title,
                        'publisher': publisher,
                        'link': link,
                        'sentiment': 'unknown',
                        'score': 0,
                        'reason': 'Sentiment analyzer unavailable',
                    })
            return None, headlines

        sentiments = []
        headlines = []

        for article in news[:10]:
            title, summary, publisher, link = _extract_article_fields(article)
            if not title:
                continue

            text = f"{title}. {summary}" if summary else title
            scores = analyzer.polarity_scores(text)
            compound = scores['compound']
            label = (
                'positive' if compound > 0.05
                else 'negative' if compound < -0.05
                else 'neutral'
            )
            sentiments.append(compound)
            headlines.append({
                'title': title,
                'publisher': publisher,
                'link': link,
                'sentiment': label,
                'score': round(compound, 3),
                'reason': _headline_reason(title, compound, label),
            })

        if not sentiments:
            return None, []

        return round(float(np.mean(sentiments)), 3), headlines

    except Exception:
        return None, []


def get_fear_greed_index():
    """
    Get the stock-market Fear & Greed Index from CNN's public data API.
    Scale: 0 (extreme fear) to 100 (extreme greed). Market-wide, not ticker-specific.
    """
    try:
        response = requests.get(
            'https://production.dataviz.cnn.io/index/fearandgreed/graphdata',
            headers={
                'User-Agent': (
                    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/124.0.0.0 Safari/537.36'
                ),
                'Accept': 'application/json, text/plain, */*',
                'Origin': 'https://www.cnn.com',
                'Referer': 'https://www.cnn.com/markets/fear-and-greed',
            },
            timeout=8,
        )
        if response.status_code != 200:
            return None

        payload = response.json().get('fear_and_greed') or {}
        score = payload.get('score')
        if score is None:
            return None

        rating = (payload.get('rating') or '').strip()
        if rating:
            classification = ' '.join(part.capitalize() for part in rating.split())
        else:
            value = int(round(float(score)))
            if value <= 24:
                classification = 'Extreme Fear'
            elif value <= 44:
                classification = 'Fear'
            elif value <= 55:
                classification = 'Neutral'
            elif value <= 75:
                classification = 'Greed'
            else:
                classification = 'Extreme Greed'

        return {
            'value': int(round(float(score))),
            'classification': classification,
            'timestamp': payload.get('timestamp'),
            'source': 'CNN',
        }
    except Exception:
        return None


def get_sentiment_summary(ticker, close_prices, volume_data=None):
    """
    Generate a comprehensive sentiment analysis summary.
    """
    sentiment_data = {
        'rsi': None,
        'rsi_signal': None,
        'volume_analysis': None,
        'news_sentiment': None,
        'news_headlines': [],
        'bullish_news': [],
        'bearish_news': [],
        'fear_greed': None,
        'overall_sentiment': 'neutral',
        'sentiment_score': 0
    }
    
    bullish_signals = 0
    bearish_signals = 0
    
    # 1. RSI Analysis
    if len(close_prices) >= 15:
        rsi = calculate_rsi(close_prices)
        sentiment_data['rsi'] = rsi
        
        if rsi > 70:
            sentiment_data['rsi_signal'] = 'overbought'
            bearish_signals += 1
        elif rsi < 30:
            sentiment_data['rsi_signal'] = 'oversold'
            bullish_signals += 1
        elif rsi > 50:
            sentiment_data['rsi_signal'] = 'bullish'
            bullish_signals += 0.5
        else:
            sentiment_data['rsi_signal'] = 'bearish'
            bearish_signals += 0.5
    
    # 2. Volume Analysis
    if volume_data is not None and len(volume_data) >= 20:
        volume_ratio, recent_vol, avg_vol = analyze_volume(volume_data)
        sentiment_data['volume_analysis'] = {
            'ratio': volume_ratio,
            'recent_avg': int(recent_vol),
            'period_avg': int(avg_vol),
            'signal': 'high' if volume_ratio > 1.5 else 'low' if volume_ratio < 0.5 else 'normal'
        }
        
        # High volume with price increase = bullish confirmation
        # High volume with price decrease = bearish confirmation
        if volume_ratio > 1.2:
            price_change = (close_prices[-1] - close_prices[-5]) / close_prices[-5]
            if price_change > 0:
                bullish_signals += 1
            else:
                bearish_signals += 1
    
    # 3. News Sentiment
    news_score, headlines = get_news_sentiment(ticker)
    sentiment_data['news_headlines'] = headlines[:8]
    sentiment_data['bullish_news'] = [h for h in headlines if h.get('sentiment') == 'positive'][:5]
    sentiment_data['bearish_news'] = [h for h in headlines if h.get('sentiment') == 'negative'][:5]
    if news_score is not None:
        sentiment_data['news_sentiment'] = news_score

        if news_score > 0.1:
            bullish_signals += 1
        elif news_score < -0.1:
            bearish_signals += 1
    
    # 4. Fear & Greed Index
    fear_greed = get_fear_greed_index()
    if fear_greed:
        sentiment_data['fear_greed'] = fear_greed
        if fear_greed['value'] > 60:
            bullish_signals += 0.5  # Greed
        elif fear_greed['value'] < 40:
            bearish_signals += 0.5  # Fear
    
    # Calculate overall sentiment
    total_signals = bullish_signals + bearish_signals
    if total_signals > 0:
        sentiment_score = (bullish_signals - bearish_signals) / total_signals
        sentiment_data['sentiment_score'] = round(sentiment_score, 2)
        
        if sentiment_score > 0.3:
            sentiment_data['overall_sentiment'] = 'bullish'
        elif sentiment_score < -0.3:
            sentiment_data['overall_sentiment'] = 'bearish'
        else:
            sentiment_data['overall_sentiment'] = 'neutral'
    
    return sentiment_data
