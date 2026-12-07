# Classroom walkthrough

1. Run `streamlit run dashboard/app.py` from the repository root. Select **Synthetic demo** and open **Overview** to show the saved forecast issue and estimated metrics for comparable jobs.
2. Open **Grid Intelligence**, select one cloud-region proxy and change the history window. Explain the past-only features, next-day forecast and error comparison.
3. Open **Recommendations** and select a job. Compare the baseline and chosen slot, inspect its deadline, region list, cost cap and kWh estimate, and download the results.
4. Open **Experiments**. Compare all four policies, inspect the region/hour heatmap, and filter the Pareto points through the workload and cloud-region selectors.
5. Open **Data & Assumptions** to explain grid proxies, fixed job power, illustrative prices and synthetic versus live data.

Screenshots are in the [screenshots folder](screenshots). Rebuild the evidence using the commands in the [README](../README.md).
