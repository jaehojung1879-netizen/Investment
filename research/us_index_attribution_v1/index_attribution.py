"""Python 3. Nasdaq Index Insights, January 2026, p.2
https://indexes.nasdaq.com/docs/NDXE%20Performance%20Update_Dec%202025.pdf
Cumulative total returns (%) through Dec 2025. SPX column uses the
reported total-return figures (17.88 in 2025), not SPX price history.
Rounded source. Descriptive, not causal. No tax, fees, or FX.
"""
import math
r={10:[503.77,264.49,298.27,202.61],5:[103.76,48.27,96.16,64.60],
   3:[136.34,65.37,86.11,43.39],1:[21.02,14.99,17.88,11.43],0:[0]*4}
def period(a,b):
    return [100*math.expm1((math.log1p(x/100)-math.log1p(y/100))/(a-b))
            for x,y in zip(r[a],r[b])]
print("period Nasdaq100 NasdaqEW SP500 SPEW N_weight S_weight N_minus_S_EW interaction")
for a,b in [(10,5),(5,3),(3,0),(10,3),(5,0),(10,0)]:
    n,e,s,f=period(a,b)
    d=(n-e)-(s-f)
    assert abs((n-s)-(e-f)-d)<1e-8
    print(f'{2026-a}-{2025-b}',*(f'{x:.2f}' for x in (n,e,s,f,n-e,s-f,e-f,d)))
for j in range(4):
    assert math.isclose(math.prod((1+period(a,b)[j]/100)**(a-b)
        for a,b in [(10,5),(5,3),(3,0)]),1+r[10][j]/100)
def relative_log(a,b):
    n,e,*_=period(a,b)
    return (a-b)*math.log((100+n)/(100+e))
print('2023-25 share of Nasdaq 10y log relative wealth gap (%)',100*relative_log(3,0)/relative_log(10,0))
# S&P DJI December 2025 dashboard p.10 annualized total returns rounded to 0.1%
# https://www.spglobal.com/spdji/en/documents/performance-reports/dashboard-sp-500-factor-2025-12.pdf
mom={10:18.1,5:19.1,3:29.7,0:0}
print('period momentum CAGR and gap to SP500, approximate pp')
for a,b in [(10,5),(5,3),(3,0),(10,3),(10,0)]:
    m=100*math.expm1((a*math.log1p(mom[a]/100)-b*math.log1p(mom[b]/100))/(a-b))
    print(f'{2026-a}-{2025-b}',round(m,2),round(m-period(a,b)[2],2))
