# from dash import Input, Output, State, html
# import pandas as pd
# import calendar
# from datetime import datetime
# from layouts import create_sentiment_card, create_performance_plot_layout
# from data_manager import fetch_stock_data
# from sentiment_analysis import fetch_news, analyze_sentiment
# import plotly.express as px

# def register_callbacks(app):
    
#     @app.callback(
#         [Output("performance-plot", "children"), 
#          Output("month-dropdown", "options"), 
#          Output("month-dropdown", "value")],
#         [Input("asset-dropdown", "value"), Input("year-dropdown", "value"), Input("month-dropdown", "value")]
#     )
#     def update_performance_plot(selected_assets, selected_year, selected_month):
    
#         # Calculate start and end dates
#         current_year = datetime.now().year
#         last_month = 12
#         if(selected_month):
#             current_month = datetime.now().month
#             if (current_year==selected_year):
#                 last_month = current_month
#                 if(selected_month>current_month):
#                     selected_month = current_month

#             last_day = calendar.monthrange(selected_year, selected_month)[1]
#             start_date = f"{selected_year}-{selected_month:02d}-01"
#             end_date = f"{selected_year}-{selected_month:02d}-{last_day}"
            
#         else:
#             start_date = f"{selected_year}-01-01"
#             end_date = f"{selected_year}-12-31"


#         month_options = [{"label": datetime(selected_year, month, 1).strftime("%B"), "value": month} for month in range(1, last_month+1)]

#         if not selected_assets:
#             return html.Div("Please select at least one asset", className="alert alert-warning"), month_options, selected_month

#         # Fetch stock data for selected assets within the selected year
#         data = fetch_stock_data(selected_assets, start_date, end_date)

#         # Generate the plot
#         fig = px.line(data, x=data.index, y=selected_assets, 
#                       labels={"value": "Closing Price", "Date": "Time", "variable": ""},
#                       template="plotly_white")
#         if(selected_month):
#             month_str = calendar.month_name[selected_month] + " "
#         else:
#             month_str = ""
#         plot_layout = create_performance_plot_layout(fig, selected_year, month_str)

        
#         return plot_layout, month_options, selected_month
    
    

#     @app.callback(
#         [Output("sentiment-results", "children"),
#          Output("error-display", "children"),
#          Output("error-display", "style")],
#         [Input("sentiment-button", "n_clicks")],
#         [State("asset-dropdown", "value")],
#         prevent_initial_call=True
#     )
#     def display_sentiment_analysis(n_clicks, selected_assets):
#         if n_clicks == 0:
#             return "", "", {"display": "none"}

#         try:
#             if not selected_assets:
#                 raise ValueError("Please select assets for sentiment analysis")

#             sentiment_output = []
#             for asset in selected_assets:
#                 news = fetch_news(asset)
#                 if not news:
#                     continue

#                 sentiments = analyze_sentiment(news)
#                 sentiment_counts = pd.Series(sentiments).value_counts(normalize=True) * 100

#                 sentiment_output.append(create_sentiment_card(asset, sentiment_counts, len(news)))

#             if not sentiment_output:
#                 return html.Div(
#                     "No news articles found for analysis",
#                     className="alert alert-warning"
#                 ), "", {"display": "none"}

#             return html.Div(sentiment_output), "", {"display": "none"}

#         except Exception as e:
#             print(f"Error in sentiment analysis: {e}")
#             return "", str(e), {"display": "block"}
# callbacks.py
from dash import Input, Output, State, html
import pandas as pd
import calendar
from datetime import datetime
from layouts import create_sentiment_card, create_performance_plot_layout
from data_manager import fetch_stock_data
from sentiment_analysis import fetch_news, analyze_sentiment
import plotly.express as px
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def register_callbacks(app):

    @app.callback(
        [Output("performance-plot", "children"),
         Output("month-dropdown", "options"),
         Output("month-dropdown", "value")],
        [Input("asset-dropdown", "value"), Input("year-dropdown", "value"), Input("month-dropdown", "value")]
    )
    def update_performance_plot(selected_assets, selected_year, selected_month):

        # Calculate start and end dates
        current_year = datetime.now().year
        last_month = 12
        if selected_month:
            current_month = datetime.now().month
            if current_year == selected_year:
                last_month = current_month
                if selected_month > current_month:
                    selected_month = current_month

            last_day = calendar.monthrange(selected_year, selected_month)[1]
            start_date = f"{selected_year}-{selected_month:02d}-01"
            end_date = f"{selected_year}-{selected_month:02d}-{last_day}"

        else:
            start_date = f"{selected_year}-01-01"
            end_date = f"{selected_year}-12-31"

        month_options = [{"label": datetime(selected_year, month, 1).strftime("%B"), "value": month}
                         for month in range(1, last_month + 1)]

        if not selected_assets:
            return html.Div("Please select at least one asset", className="alert alert-warning"), month_options, selected_month

        # Fetch stock data for selected assets within the selected year
        try:
            data = fetch_stock_data(selected_assets, start_date, end_date)
        except Exception as e:
            logger.exception("Error fetching stock data: %s", e)
            # Show friendly error in UI
            err_div = html.Div(f"Error fetching stock data: {e}", className="alert alert-danger")
            return err_div, month_options, selected_month

        # Convert MultiIndex (Date, Ticker) -> wide DataFrame Date x Ticker if needed
        try:
            if isinstance(data.index, pd.MultiIndex):
                # prefer 'Close' column
                if "Close" in data.columns:
                    close_df = data["Close"].unstack(level="Ticker")  # Date index, columns = tickers
                elif "Adj Close" in data.columns:
                    close_df = data["Adj Close"].unstack(level="Ticker")
                else:
                    # fallback to the first numeric column
                    numeric_cols = data.select_dtypes("number").columns
                    if len(numeric_cols) > 0:
                        first_col = numeric_cols[0]
                        close_df = data[first_col].unstack(level="Ticker")
                    else:
                        raise ValueError("No numeric column found in fetched stock data")

                # Reset index to make Date a normal column for Plotly Express
                plot_df = close_df.reset_index().rename(columns={"index": "Date"})
            else:
                # already wide or single-index DataFrame
                df = data.copy()
                if not isinstance(df.index, pd.DatetimeIndex):
                    df.index = pd.to_datetime(df.index, errors='coerce')
                plot_df = df.reset_index().rename(columns={"index": "Date"})

            # Ensure we only attempt to plot available tickers (avoid KeyError)
            cols_available = [c for c in selected_assets if c in plot_df.columns]
            if not cols_available:
                raise ValueError("No requested tickers present in fetched data")

            fig = px.line(plot_df, x="Date", y=cols_available,
                          labels={"value": "Closing Price", "Date": "Time", "variable": ""},
                          template="plotly_white")

            month_str = (calendar.month_name[selected_month] + " ") if selected_month else ""
            plot_layout = create_performance_plot_layout(fig, selected_year, month_str)
            return plot_layout, month_options, selected_month

        except Exception as e:
            logger.exception("Plot creation failed: %s", e)
            # Return an informative message rather than letting Dash 500
            err_div = html.Div(f"Unable to create performance plot: {e}", className="alert alert-warning")
            # You may still want to return an empty layout; using err_div here so user sees message in UI
            return err_div, month_options, selected_month

    @app.callback(
        [Output("sentiment-results", "children"),
         Output("error-display", "children"),
         Output("error-display", "style")],
        [Input("sentiment-button", "n_clicks")],
        [State("asset-dropdown", "value")],
        prevent_initial_call=True
    )
    def display_sentiment_analysis(n_clicks, selected_assets):
        if n_clicks == 0:
            return "", "", {"display": "none"}

        try:
            if not selected_assets:
                raise ValueError("Please select assets for sentiment analysis")

            sentiment_output = []
            # Collect errors to surface if nothing succeeds
            errors = []

            for asset in selected_assets:
                try:
                    news = fetch_news(asset)
                except Exception as e:
                    logger.exception("Failed to fetch news for %s: %s", asset, e)
                    errors.append(f"{asset}: news fetch error")
                    continue

                if not news:
                    logger.info("No news found for %s", asset)
                    continue

                # analyze_sentiment may raise; protect each call
                try:
                    sentiments = analyze_sentiment(news)
                except Exception as e:
                    logger.exception("Error in sentiment analysis for %s: %s", asset, e)
                    errors.append(f"{asset}: sentiment analysis error")
                    continue

                # If analyze_sentiment returns a single string or unexpected shape, guard
                if isinstance(sentiments, str):
                    # wrap single label into a list
                    sentiments = [sentiments]

                try:
                    sentiment_counts = pd.Series(sentiments).value_counts(normalize=True) * 100
                except Exception as e:
                    logger.exception("Failed to compute sentiment counts for %s: %s", asset, e)
                    errors.append(f"{asset}: result processing error")
                    continue

                sentiment_output.append(create_sentiment_card(asset, sentiment_counts, len(news)))

            if not sentiment_output:
                # If there were errors, show them; otherwise tell user no news found
                if errors:
                    err_text = " ; ".join(errors)
                    return "", err_text, {"display": "block"}
                else:
                    return html.Div("No news articles found for analysis", className="alert alert-warning"), "", {"display": "none"}

            return html.Div(sentiment_output), "", {"display": "none"}

        except Exception as e:
            logger.exception("Unhandled error in sentiment analysis: %s", e)
            return "", str(e), {"display": "block"}
