from inputs import get
from books import simulate
from extra import extra, cash_check
from signals import inference, crossing, robustness
from events import compare
from paired_check import check
from test_synthetic import test_prerequisites, test_contribution_tax_and_same_close

if __name__ == "__main__":
    test_prerequisites()
    test_contribution_tax_and_same_close()
    a, z = get()
    inference(a, z)
    crossing(a)
    paths = simulate(a, z)
    compare(a, z, paths)
    extra(a, z, paths)
    cash_check(a, z, paths)
    check()
    robustness(paths)
