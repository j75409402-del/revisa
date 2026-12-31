#!/usr/bin/env python3
"""revisa — Revisión de una empresa en 10 segundos, con datos oficiales de la SEC.

Uso: revisa AAPL
Hecho por @MakarovsRD con IA. Herramienta educativa, no es consejo de inversión.
"""
from __future__ import annotations

import argparse
import textwrap
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

VERSION = "1.0.0"
USER_AGENT = os.environ.get(
    "REVISA_USER_AGENT", "MakarovsRD-revisa/1.0 (herramienta educativa; contacto @MakarovsRD en X)"
)
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
CACHE_DIR = Path(os.environ.get("REVISA_CACHE", Path.home() / ".cache" / "revisa"))
CACHE_TTL = 12 * 3600

GOLD = "#D4A853"
GREEN = "#2DD4A0"
RED = "#F06464"
YELLOW = "#F2C94C"
TEXT = "#F3F5F8"
MUTED = "#94A3B8"
DIM = "#64748B"

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}

# ADR extranjeros que cotizan en EE. UU. (OTC) pero no aparecen en el mapa de
# tickers de la SEC porque no presentan estados financieros allí.
# CIK según el índice de EDGAR (búsqueda por nombre "Schneider Electric").
KNOWN_FOREIGN_ADRS = {
    "SBGSY": (923734, "Schneider Electric SA"),
    "SBGSF": (923734, "Schneider Electric SA"),
}


class RevisaError(Exception):
    """Error que se muestra al usuario con un mensaje claro."""


# --------------------------------------------------------------------------- #
# Descarga (SEC EDGAR)
# --------------------------------------------------------------------------- #
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})
_last_request = 0.0


def _get(url: str, cache_name: str, allow_404: bool = False):
    """GET con caché local y pausa entre peticiones (la SEC permite máx. 10 por segundo)."""
    global _last_request
    path = CACHE_DIR / cache_name
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL:
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    wait = 0.15 - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    try:
        resp = _session.get(url, timeout=30)
    except requests.RequestException as exc:
        raise RevisaError(f"No pude conectar con la SEC ({exc.__class__.__name__}). Revisa tu conexión.")
    finally:
        _last_request = time.time()
    if resp.status_code == 404 and allow_404:
        return None
    if resp.status_code == 429:
        raise RevisaError("La SEC está limitando las peticiones. Espera un minuto y vuelve a intentar.")
    if resp.status_code != 200:
        raise RevisaError(f"La SEC respondió con el código {resp.status_code}.")
    data = resp.json()
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
    except OSError:
        pass
    return data


def find_company(ticker: str):
    """Devuelve (cik, nombre) o None si el ticker no está en el mapa de la SEC."""
    data = _get(TICKERS_URL, "company_tickers.json")
    wanted = {ticker, ticker.replace(".", "-"), ticker.replace("-", ".")}
    for row in data.values():
        if str(row.get("ticker", "")).upper() in wanted:
            return int(row["cik_str"]), row["title"]
    return None


# --------------------------------------------------------------------------- #
# Extracción de cifras anuales (XBRL)
# --------------------------------------------------------------------------- #
@dataclass
class Fact:
    value: float
    end: str
    tag: str
    form: str
    accn: str


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _annual_rows(facts: dict, tag: str, duration: bool) -> list[dict]:
    for ns in ("us-gaap", "ifrs-full"):
        concept = facts.get(ns, {}).get(tag)
        if not concept:
            continue
        units = concept.get("units", {})
        rows = units.get("USD")
        if rows is None:
            continue  # solo trabajamos con cifras en dólares
        out = []
        for r in rows:
            if r.get("form") not in ANNUAL_FORMS or r.get("fp") != "FY":
                continue
            if duration:
                if "start" not in r or not (330 <= _days(r["start"], r["end"]) <= 400):
                    continue
            elif "start" in r:
                continue
            out.append(r)
        if out:
            return out
    return []


def pick(facts: dict, tags: list[str], end: str | None, duration: bool) -> Fact | None:
    """Valor anual con cierre en 'end', probando las etiquetas XBRL en orden.

    Si hay varias versiones del mismo dato (comparativos de informes posteriores),
    se usa la presentada más recientemente.
    """
    if end is None:
        return None
    for tag in tags:
        rows = [r for r in _annual_rows(facts, tag, duration) if r["end"] == end]
        if rows:
            r = max(rows, key=lambda x: x.get("filed", ""))
            return Fact(float(r["val"]), r["end"], tag, r["form"], r["accn"])
    return None


def latest_period(facts: dict):
    """Último cierre anual reportado: (fecha, año fiscal, formulario)."""
    best = None
    probes = [("NetIncomeLoss", True), ("ProfitLoss", True), ("Assets", False), ("Revenues", True),
              ("RevenueFromContractWithCustomerExcludingAssessedTax", True), ("Revenue", True)]
    for tag, duration in probes:
        for r in _annual_rows(facts, tag, duration):
            key = (r["end"], r.get("filed", ""))
            if best is None or key > best[0]:
                best = (key, r)
    if not best:
        return None
    r = best[1]
    return r["end"], r.get("fy"), r["form"].replace("/A", "")


def previous_period_end(facts: dict, end: str) -> str | None:
    ends = set()
    for tag in ("NetIncomeLoss", "ProfitLoss", "Revenues",
                "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenue"):
        for r in _annual_rows(facts, tag, True):
            if 330 <= _days(r["end"], end) <= 400:
                ends.add(r["end"])
    return max(ends) if ends else None


TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                "SalesRevenueGoodsNet", "RevenuesNetOfInterestExpense", "Revenue",
                "RevenueFromContractsWithCustomers"],
    "net_income": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
                   "ProfitLossAttributableToOwnersOfParent"],
    "operating_income": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "assets": ["Assets"],
    "liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
               "EquityAttributableToOwnersOfParent", "Equity"],
    "equity_incl_nci": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashAndCashEquivalents",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
            "CashFlowsFromUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsForPropertyPlantAndEquipment",
              "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"],
    "ltd_total": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
                  "DebtAndCapitalLeaseObligations", "Borrowings"],
    "ltd_noncurrent": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
                       "NoncurrentPortionOfNoncurrentBorrowings", "LongtermBorrowings"],
    "ltd_current": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent",
                    "CurrentPortionOfLongtermBorrowings"],
    "debt_current": ["DebtCurrent"],
}


@dataclass
class Debt:
    total: float | None = None
    long_term: float | None = None
    detail: list[str] = field(default_factory=list)


def debt_figures(facts: dict, end: str) -> Debt:
    """Deuda financiera = deuda de largo plazo (incluida su parte corriente)
    + préstamos a corto plazo y papel comercial no incluidos en lo anterior."""
    g = lambda key: pick(facts, TAGS[key], end, False)
    total_tag, noncur, cur, debt_cur = g("ltd_total"), g("ltd_noncurrent"), g("ltd_current"), g("debt_current")
    d = Debt()
    current_portion_included = False
    if total_tag:
        d.total = total_tag.value
        d.detail.append(total_tag.tag)
        if noncur:
            d.long_term = noncur.value
        elif cur:
            d.long_term = total_tag.value - cur.value
        else:
            d.long_term = total_tag.value
        current_portion_included = True
    elif noncur or cur:
        d.long_term = noncur.value if noncur else 0.0
        d.total = d.long_term + (cur.value if cur else 0.0)
        d.detail += [f.tag for f in (noncur, cur) if f]
        current_portion_included = bool(cur)
    if d.total is None:
        return d
    short = pick(facts, ["ShortTermBorrowings"], end, False)
    cp = pick(facts, ["CommercialPaper"], end, False)
    if short:
        d.total += short.value
        d.detail.append("ShortTermBorrowings")
    elif cp:
        d.total += cp.value
        d.detail.append("CommercialPaper")
    other = pick(facts, ["OtherShortTermBorrowings"], end, False)
    if other:
        d.total += other.value
        d.detail.append("OtherShortTermBorrowings")
    if debt_cur and not current_portion_included and not cur and not short and not cp:
        d.total += debt_cur.value
        d.detail.append("DebtCurrent")
    return d


@dataclass
class CompanyData:
    ticker: str
    name: str
    cik: int
    fy: int | None
    form: str
    end: str
    prev_end: str | None
    v: dict = field(default_factory=dict)
    debt: Debt | None = None
    accn: str = ""


def _no_xbrl_message(name: str, ticker: str) -> RevisaError:
    return RevisaError(
        f"{name} ({ticker}) no presenta sus estados financieros ante la SEC.\n"
        "Muchas empresas extranjeras cotizan en Estados Unidos como ADR y "
        "reportan solo a su regulador local, así que esta herramienta "
        "todavía no puede revisarlas."
    )


def load_company(ticker: str) -> CompanyData:
    ticker = ticker.upper().strip().lstrip("$")
    found = find_company(ticker)
    if found is None:
        if ticker in KNOWN_FOREIGN_ADRS:
            raise _no_xbrl_message(KNOWN_FOREIGN_ADRS[ticker][1], ticker)
        raise RevisaError(
            f"No encontré el ticker {ticker} en la lista oficial de la SEC.\n"
            "Revisa que esté bien escrito y usa el ticker estadounidense (por ejemplo AAPL)."
        )
    cik, name = found
    doc = _get(FACTS_URL.format(cik=cik), f"companyfacts_{cik:010d}.json", allow_404=True)
    if doc is None or not doc.get("facts"):
        raise _no_xbrl_message(name, ticker)
    facts = doc["facts"]
    period = latest_period(facts)
    if period is None:
        raise _no_xbrl_message(doc.get("entityName", name), ticker)
    end, fy, form = period
    prev_end = previous_period_end(facts, end)
    v: dict[str, Fact | None] = {}
    for key in ("revenue", "net_income", "operating_income", "ocf", "capex"):
        v[key] = pick(facts, TAGS[key], end, True)
    for key in ("assets", "liabilities", "equity", "cash"):
        v[key] = pick(facts, TAGS[key], end, False)
    v["revenue_prev"] = pick(facts, TAGS["revenue"], prev_end, True) if prev_end else None
    if v["liabilities"] is None and v["assets"]:
        eq_all = pick(facts, TAGS["equity_incl_nci"], end, False) or v["equity"]
        if eq_all:
            v["liabilities"] = Fact(v["assets"].value - eq_all.value, end,
                                    "Assets − patrimonio total (calculado)", form, v["assets"].accn)
    if fy is None:
        fy = int(end[:4])
    accn = next((f.accn for f in v.values() if f), "")
    return CompanyData(ticker, doc.get("entityName", name), cik, fy, form, end, prev_end,
                       v, debt_figures(facts, end), accn)


# --------------------------------------------------------------------------- #
# Revisiones
# --------------------------------------------------------------------------- #
OK, WARN, BAD, NA = "ok", "warn", "bad", "na"


@dataclass
class Check:
    title: str
    status: str
    value: str
    rule: str
    note: str = ""


def val(c: CompanyData, key: str) -> float | None:
    f = c.v.get(key)
    return f.value if f else None


def run_checks(c: CompanyData) -> list[Check]:
    out: list[Check] = []
    rev, rev_prev = val(c, "revenue"), val(c, "revenue_prev")
    ni, oi = val(c, "net_income"), val(c, "operating_income")
    eq, cash = val(c, "equity"), val(c, "cash")
    ocf, capex = val(c, "ocf"), val(c, "capex")
    debt = c.debt.total if c.debt else None
    lt_debt = c.debt.long_term if c.debt else None

    rule = "verde: suben\namarillo: bajan menos de 5%\nrojo: bajan 5% o más"
    note = "Vender más que el año anterior suele indicar un negocio que avanza."
    if rev is not None and rev_prev:
        g = rev / rev_prev - 1
        st = OK if g > 0 else (WARN if g > -0.05 else BAD)
        out.append(Check("Ventas frente al año anterior", st,
                         f"{pct(g, sign=True)}\naño anterior: {money(rev_prev)}\neste año:     {money(rev)}", rule, note))
    else:
        out.append(Check("Ventas frente al año anterior", NA, "sin dato", rule, note))

    rule = "verde: ganancia neta mayor que cero\nrojo: ganancia neta negativa o cero"
    note = "Ganar dinero después de todos los gastos, intereses e impuestos."
    if ni is not None:
        out.append(Check("Ganancia neta positiva", OK if ni > 0 else BAD, money(ni), rule, note))
    else:
        out.append(Check("Ganancia neta positiva", NA, "sin dato", rule, note))

    rule = "verde: 10% o más\namarillo: entre 0% y 10%\nrojo: negativo"
    note = "De cada dólar que vende, cuánto le queda como ganancia."
    if ni is not None and rev:
        m = ni / rev
        out.append(Check("Margen neto", OK if m >= 0.10 else (WARN if m >= 0 else BAD), pct(m), rule, note))
    else:
        out.append(Check("Margen neto", NA, "sin dato", rule, note))

    rule = "verde: 15% o más\namarillo: entre 5% y 15%\nrojo: menos de 5%"
    note = "Lo que queda de cada dólar vendido tras los costos de operar el negocio."
    if oi is not None and rev:
        m = oi / rev
        out.append(Check("Margen operativo", OK if m >= 0.15 else (WARN if m >= 0.05 else BAD), pct(m), rule, note))
    else:
        out.append(Check("Margen operativo", NA, "sin dato", rule, note))

    rule = "verde: hasta 1,0x\namarillo: hasta 2,0x\nrojo: más de 2,0x"
    note = "Deuda financiera por cada dólar que pertenece a los accionistas."
    if debt is not None and eq is not None:
        if eq <= 0:
            out.append(Check("Deuda frente al patrimonio", BAD,
                             f"patrimonio negativo\n{money(eq)}", rule, note))
        else:
            r = debt / eq
            out.append(Check("Deuda frente al patrimonio", OK if r <= 1.0 else (WARN if r <= 2.0 else BAD),
                             f"{num(r)}x\ndeuda {money(debt)}\npatrimonio {money(eq)}", rule, note))
    else:
        out.append(Check("Deuda frente al patrimonio", NA, "sin dato", rule, note))

    rule = "verde: la caja cubre esa deuda\namarillo: cubre al menos la mitad\nrojo: cubre menos de la mitad"
    note = "Solo efectivo y equivalentes; no incluye inversiones a corto plazo."
    if cash is not None and lt_debt is not None:
        if lt_debt <= 0:
            out.append(Check("Caja vs. deuda de largo plazo", OK,
                             f"sin deuda de largo plazo\ncaja {money(cash)}", rule, note))
        else:
            r = cash / lt_debt
            out.append(Check("Caja vs. deuda de largo plazo",
                             OK if r >= 1 else (WARN if r >= 0.5 else BAD),
                             f"{num(r)}x\ncaja {money(cash)}\ndeuda de largo plazo {money(lt_debt)}", rule, note))
    else:
        out.append(Check("Caja vs. deuda de largo plazo", NA, "sin dato", rule, note))

    rule = "verde: flujo operativo − capex > 0\nrojo: flujo operativo − capex ≤ 0"
    note = "El efectivo que queda después de invertir en el propio negocio."
    if ocf is not None and capex is not None:
        fcf = ocf - abs(capex)
        out.append(Check("Flujo de caja libre positivo", OK if fcf > 0 else BAD,
                         f"{money(fcf)}\noperativo {money(ocf)}\ncapex {money(abs(capex))}", rule, note))
    else:
        out.append(Check("Flujo de caja libre positivo", NA, "sin dato", rule, note))

    rule = "verde: 15% o más\namarillo: entre 5% y 15%\nrojo: menos de 5%"
    note = "Ganancia por cada dólar de patrimonio. La recompra de acciones puede inflarlo."
    if ni is not None and eq is not None and eq > 0:
        r = ni / eq
        out.append(Check("Retorno sobre patrimonio (ROE)", OK if r >= 0.15 else (WARN if r >= 0.05 else BAD),
                         pct(r), rule, note))
    elif eq is not None and eq <= 0:
        out.append(Check("Retorno sobre patrimonio (ROE)", NA, "sin dato (patrimonio negativo o cero)", rule, note))
    else:
        out.append(Check("Retorno sobre patrimonio (ROE)", NA, "sin dato", rule, note))
    return out


# --------------------------------------------------------------------------- #
# Formato (números en formato español: punto de miles, coma decimal)
# --------------------------------------------------------------------------- #
def num(x: float, d: int = 2) -> str:
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x: float, sign: bool = False) -> str:
    s = num(x * 100, 1) + "%"
    return ("+" + s) if sign and x > 0 else s


def millones(x: float) -> str:
    """US$215.938 millones (formato español: punto de miles)."""
    a = abs(x)
    sign = "-" if x < 0 else ""
    if a >= 1e9:
        return f"{sign}US${num(a / 1e6, 0)} millones"
    if a >= 1e6:
        return f"{sign}US${num(a / 1e6, 1)} millones"
    return f"{sign}US${num(a, 0)}"


def money(x: float) -> str:
    return millones(x)


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def fecha(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


MARK = {OK: ("✓", GREEN), WARN: ("~", YELLOW), BAD: ("✗", RED), NA: ("·", DIM)}
LABEL = {OK: "cumple", WARN: "a revisar", BAD: "no cumple", NA: "sin dato"}


# --------------------------------------------------------------------------- #
# Interfaz
# --------------------------------------------------------------------------- #
class UI:
    def __init__(self, animate: bool = True, speed: float = 1.0, width: int | None = None):
        env = {k: v for k, v in os.environ.items() if not (k in ("COLUMNS", "LINES") and not v.strip())}
        self.console = Console(highlight=False, width=width, _environ=env)
        if width:
            self.console.width = width
        self.animate = animate and self.console.is_terminal
        self.speed = speed

    def pause(self, s: float):
        if self.animate:
            time.sleep(s * self.speed)

    def header(self):
        t = Text(justify="center")
        t.append("◆ MAKAROV ", style=f"bold {GOLD}")
        t.append("· REVISA\n", style=f"bold {TEXT}")
        t.append("Revisión de una empresa en 10 segundos", style=MUTED)
        self.console.print(Panel(t, border_style=GOLD, box=box.HEAVY, padding=(0, 1)))

    def step(self, label: str, done, work, seconds: float = 0.9, ok=None):
        if self.animate:
            spin = Spinner("dots", text=Text(f" {label}", style=MUTED), style=GOLD)
            with Live(spin, console=self.console, refresh_per_second=20, transient=True):
                start = time.time()
                result = work()
                left = seconds * self.speed - (time.time() - start)
                if left > 0:
                    time.sleep(left)
        else:
            result = work()
        line = Text(" ")
        good = ok(result) if ok else True
        line.append("✓ " if good else "· ", style=f"bold {GREEN}" if good else YELLOW)
        line.append(done(result) if callable(done) else done, style=TEXT)
        self.console.print(line)
        return result

    def show_check(self, i: int, n: int, c: Check, seconds: float = 0.7):
        if self.animate:
            label = f" [{i}/{n}] Revisando: {c.title}..."
            if len(label) + 3 > self.console.width:
                label = f" [{i}/{n}] Revisando..."
            spin = Spinner("dots", text=Text(label, style=MUTED), style=GOLD)
            with Live(spin, console=self.console, refresh_per_second=20, transient=True):
                time.sleep(seconds * self.speed)
        mark, color = MARK[c.status]
        head = Text(" ")
        head.append(f"[{i}/{n}] ", style=DIM)
        head.append(f"{mark} ", style=f"bold {color}")
        head.append(c.title, style=f"bold {TEXT}")
        self.console.print(head)
        w = self.console.width
        ind = "       " if w >= 72 else "  "
        parts = c.value.split("\n")
        body = Text(ind)
        body.append(parts[0], style=f"bold {color}" if c.status != NA else MUTED)
        body.append(f"   {LABEL[c.status]}", style=color)
        self.console.print(body)
        for extra in parts[1:]:
            self.console.print(Text(ind + extra, style=TEXT))
        for j, rl in enumerate(c.rule.split("\n")):
            regla = Text(ind)
            regla.append("Regla: " if j == 0 else "       ", style=DIM)
            regla.append(rl, style=MUTED)
            self.console.print(regla)
        if c.note and w >= 84:
            self.console.print(Text(ind + c.note, style=DIM))
        self.pause(0.2)


def key_figures(c: CompanyData) -> Table:
    t = Table(box=box.SIMPLE_HEAD, show_header=True, header_style=f"bold {GOLD}",
              border_style=DIM, padding=(0, 1), expand=False)
    t.add_column("CIFRAS CLAVE", style=MUTED)
    t.add_column(f"AÑO FISCAL {c.fy}", justify="right", style=f"bold {TEXT}")
    t.caption = "en millones de dólares (US$)"
    t.caption_style = DIM
    rows = [("Ventas", "revenue"), ("Ganancia neta", "net_income"),
            ("Ganancia operativa", "operating_income"), ("Activos totales", "assets"),
            ("Pasivos totales", "liabilities"), ("Patrimonio", "equity"),
            ("Efectivo y equivalentes", "cash"), ("Flujo de caja operativo", "ocf")]
    for label, key in rows:
        x = val(c, key)
        t.add_row(label, num(x / 1e6, 0) if x is not None else "sin dato")
    if c.debt and c.debt.total is not None:
        t.add_row("Deuda financiera", num(c.debt.total / 1e6, 0))
    return t


def summary(c: CompanyData, checks: list[Check], console: Console, animate: bool, speed: float):
    scored = [x for x in checks if x.status != NA]
    pts = sum(1 if x.status == OK else 0.5 if x.status == WARN else 0 for x in scored)
    n_ok = sum(x.status == OK for x in checks)
    n_warn = sum(x.status == WARN for x in checks)
    n_bad = sum(x.status == BAD for x in checks)
    n_na = sum(x.status == NA for x in checks)
    width = 30 if console.width >= 56 else 24
    filled_total = round(width * pts / len(scored)) if scored else 0
    score_line = Text()
    score_line.append(f"{num(pts, 1)} / {len(scored)}", style=f"bold {GOLD}")
    score_line.append(" puntos", style=MUTED)
    counts = Text()
    narrow = console.width < 56
    sep = chr(10) if narrow else "   "
    counts.append(f"✓ {n_ok} cumplen", style=GREEN)
    counts.append(sep)
    counts.append(f"~ {n_warn} a revisar", style=YELLOW)
    counts.append(sep)
    counts.append(f"✗ {n_bad} no cumplen", style=RED)
    if n_na:
        counts.append(sep)
        counts.append(f"· {n_na} sin dato", style=DIM)
    if console.width >= 60:
        note = Text("Verde = 1 · amarillo = 0,5 · rojo = 0 puntos.\n"
                    "Resumen educativo, no es señal de compra o venta.", style=DIM)
    else:
        note = Text("Verde = 1 · amarillo = 0,5 · rojo = 0\n"
                    "Educativo: no es señal de compra o venta.", style=DIM)

    def panel(filled: int):
        bar = Text()
        bar.append("█" * filled, style=GOLD)
        bar.append("░" * (width - filled), style=DIM)
        return Panel(Group(score_line, bar, Text(""), counts, Text(""), note),
                     title=Text(f" RESUMEN · {c.ticker} ", style=f"bold {GOLD}"),
                     border_style=GOLD, box=box.HEAVY, padding=(0, 1), expand=False)

    if animate:
        with Live(panel(0), console=console, refresh_per_second=30, transient=True) as live:
            for k in range(1, filled_total + 1):
                time.sleep(0.045 * speed)
                live.update(panel(k))
            time.sleep(0.3 * speed)
    console.print(panel(filled_total))


def footer(c: CompanyData | None, console: Console):
    console.print()
    if c:
        src = f"Datos oficiales de la SEC ({c.form} año fiscal {c.fy})."
        if len(src) > console.width:
            src = f"Datos oficiales de la SEC\n({c.form} año fiscal {c.fy})."
    else:
        src = "Datos oficiales de la SEC (EDGAR)."
    console.print(Text(src, style=MUTED))
    disc = "Herramienta educativa, no es consejo de inversión."
    if len(disc) + 1 + len("@MakarovsRD") <= console.width:
        console.print(Text(disc + " ", style=MUTED) + Text("@MakarovsRD", style=f"bold {GOLD}"))
    else:
        console.print(Text("Herramienta educativa,", style=MUTED))
        console.print(Text("no es consejo de inversión. ", style=MUTED) + Text("@MakarovsRD", style=f"bold {GOLD}"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="revisa",
        description="Revisión de una empresa en 10 segundos con datos oficiales de la SEC.")
    p.add_argument("ticker", nargs="?", help="ticker de EE. UU., por ejemplo AAPL")
    p.add_argument("--sin-animacion", action="store_true", help="muestra el resultado sin animaciones")
    p.add_argument("--velocidad", type=float, default=1.0,
                   help="factor de velocidad de la animación (1.0 normal, 0.5 más rápida)")
    p.add_argument("--ancho", type=int, default=None, help="ancho fijo de la salida en columnas")
    p.add_argument("--version", action="version", version=f"revisa {VERSION}")
    args = p.parse_args(argv)
    if not args.ticker:
        p.print_help()
        return 1
    velocidad = args.velocidad if args.velocidad != 1.0 else float(os.environ.get("REVISA_VELOCIDAD", "1.0"))
    ui = UI(animate=not args.sin_animacion, speed=velocidad, width=args.ancho)
    console = ui.console
    ticker = args.ticker.upper().strip().lstrip("$")
    ui.header()
    c = None
    try:
        found = ui.step(f"Buscando {ticker} en la lista de la SEC...",
                        lambda f: f"{ticker} encontrado en la lista de la SEC" if f
                        else f"{ticker} no está en la lista de la SEC",
                        lambda: find_company(ticker), 0.8, ok=lambda f: f is not None)
        c = ui.step("Descargando datos XBRL de EDGAR...",
                    lambda c: f"Datos oficiales descargados: {c.name}",
                    lambda: load_company(ticker), 1.0)
        ui.step("Leyendo el último informe anual...",
                lambda _: f"{c.form} año fiscal {c.fy} · cierre {fecha(c.end)}",
                lambda: None, 0.7)
        console.print()
        console.print(key_figures(c))
        console.print(Text(f" Fuente: {c.form}, accession {c.accn}", style=DIM))
        console.print()
        checks = run_checks(c)
        for i, chk in enumerate(checks, 1):
            ui.show_check(i, len(checks), chk)
        console.print()
        summary(c, checks, console, ui.animate, ui.speed)
        footer(c, console)
        return 0
    except RevisaError as exc:
        console.print()
        lines = str(exc).split("\n")
        w = console.width
        pieces = textwrap.wrap(lines[0], w - 2) or [""]
        for k, piece in enumerate(pieces):
            console.print(Text("✗ " if k == 0 else "  ", style=f"bold {RED}") + Text(piece, style=TEXT))
        for line in lines[1:]:
            for piece in textwrap.wrap(line, w - 2):
                console.print(Text("  " + piece, style=MUTED))
        footer(c, console)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

