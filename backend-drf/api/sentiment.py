"""
Market Sentiment Analysis Module

This module provides sentiment analysis from multiple sources:
1. RSI (Relative Strength Index) - Technical indicator
2. Volume Analysis - Trading activity
3. News Sentiment - Using VADER sentiment analysis on stock news
"""

import time
import numpy as np
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

EST = ZoneInfo('America/New_York')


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
    """Support both legacy and newer yfinance / Yahoo search news shapes."""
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
    published_ts = (
        article.get('providerPublishTime')
        or content.get('providerPublishTime')
        or content.get('pubDate')
        or content.get('displayTime')
        or None
    )
    published_at = ''
    if published_ts is not None:
        try:
            if isinstance(published_ts, str) and not published_ts.isdigit():
                dt = datetime.fromisoformat(published_ts.replace('Z', '+00:00'))
            else:
                ts = float(published_ts)
                # Yahoo sometimes returns ms
                if ts > 1e12:
                    ts = ts / 1000.0
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            published_at = dt.astimezone(EST).strftime('%b %d, %Y %I:%M %p ET')
        except Exception:
            published_at = ''
    return title, summary, publisher, link, published_at, published_ts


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


def _yahoo_search_news(query, count=20):
    """Hit Yahoo search directly with a cache-busting timestamp on every call."""
    url = 'https://query2.finance.yahoo.com/v1/finance/search'
    headers = {
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/124.0.0.0 Safari/537.36'
        ),
        'Accept': 'application/json',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
    }
    params = {
        'q': query,
        'quotesCount': 0,
        'newsCount': count,
        'listsCount': 0,
        '_': int(time.time() * 1000),  # force a fresh request each click
    }
    response = requests.get(url, params=params, headers=headers, timeout=8)
    response.raise_for_status()
    return response.json().get('news') or []


def _article_relevance(article, ticker):
    """Higher score = more relevant to this ticker."""
    ticker = ticker.upper()
    related = [t.upper() for t in (article.get('relatedTickers') or [])]
    title = (article.get('title') or '').upper()
    score = 0
    if ticker in related:
        score += 3
    if ticker in title.split() or f'({ticker})' in title or f' {ticker} ' in f' {title} ':
        score += 2
    return score


def _fetch_ticker_news(ticker, count=15):
    """
    Always fetch fresh news for the ticker on each prediction click.
    Uses Yahoo's search API (Ticker.news is often down) with cache busting,
    merges a couple of queries, dedupes, and sorts newest-first.
    """
    import yfinance as yf

    collected = []

    # 1) Prefer live Yahoo search (refreshed every request)
    for query in (ticker, f'{ticker} stock'):
        try:
            collected.extend(_yahoo_search_news(query, count=count))
        except Exception:
            pass

    # 2) Optional yfinance fallbacks if search returned nothing
    if not collected:
        try:
            collected.extend(yf.Ticker(ticker).get_news(count=count) or [])
        except Exception:
            pass
    if not collected:
        try:
            collected.extend(yf.Search(ticker, news_count=count).news or [])
        except Exception:
            pass

    # Deduplicate by uuid / link / title
    seen = set()
    unique = []
    for article in collected:
        key = (
            article.get('uuid')
            or article.get('id')
            or article.get('link')
            or (article.get('title') or '').strip().lower()
        )
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(article)

    # Prefer ticker-tagged / titled articles, then newest
    def sort_key(article):
        pub = article.get('providerPublishTime') or 0
        try:
            pub = float(pub)
        except (TypeError, ValueError):
            pub = 0
        return (_article_relevance(article, ticker), pub)

    unique.sort(key=sort_key, reverse=True)

    relevant = [a for a in unique if _article_relevance(a, ticker) > 0]
    return (relevant or unique)[:count]


def get_news_sentiment(ticker):
    """
    Get fresh news sentiment for a ticker on every call.
    Returns average sentiment score and per-headline details with reasons.
    """
    try:
        news = _fetch_ticker_news(ticker, count=15)
        if not news:
            return None, []

        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
            analyzer = SentimentIntensityAnalyzer()
        except ImportError:
            headlines = []
            for article in news[:8]:
                title, _, publisher, link, published_at, _ = _extract_article_fields(article)
                if title:
                    headlines.append({
                        'title': title,
                        'publisher': publisher,
                        'link': link,
                        'published_at': published_at,
                        'sentiment': 'unknown',
                        'score': 0,
                        'reason': 'Sentiment analyzer unavailable',
                    })
            return None, headlines

        sentiments = []
        headlines = []

        for article in news[:15]:
            title, summary, publisher, link, published_at, _ = _extract_article_fields(article)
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
                'published_at': published_at,
                'sentiment': label,
                'score': round(compound, 3),
                'reason': _headline_reason(title, compound, label),
            })

        if not sentiments:
            return None, []

        # Keep newest order from fetch; bullish/bearish slices preserve that order
        return round(float(np.mean(sentiments)), 3), headlines

    except Exception as exc:
        # Keep prediction working even if news refresh fails
        print(f"[sentiment] news refresh failed for {ticker}: {type(exc).__name__}: {exc}")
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
