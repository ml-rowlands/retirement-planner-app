# Historical Returns Data

Source: Approximated from Damodaran Online (NYU Stern) "Annual Returns on Stock, T.Bonds and T.Bills"
(https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html)

Columns:
- `year`: Calendar year
- `stocks`: Total return, S&P 500 (dividends reinvested)
- `bonds`: Total return, US 10-Year Treasury Bond (intermediate government)
- `tbills`: Total return, US 3-Month Treasury Bill (cash proxy)
- `inflation`: Annual CPI change (US Bureau of Labor Statistics)

Coverage: 1928–2024 (97 years)

**Update instructions:** Download the latest Damodaran spreadsheet each year and append the new row.
The block bootstrap engine uses these rows as contiguous blocks, so keep the data in chronological order.
