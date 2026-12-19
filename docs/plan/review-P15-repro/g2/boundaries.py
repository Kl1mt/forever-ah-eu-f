"""Area G2: where each user rule fires, at the boundary (prints; nothing fails)."""
from fah.alerts import rules as r

def m(mn, mk, z=None):
    return r.UserState(market={(111, 1): r.Market(5, "Thing", mn, mk, z)})

def held(kind, params, state):
    return bool(r.conditions(r.Rule(1, 1, kind, params), state))

P = {"house_id": 111, "sku_id": 1}
print("price_below 2000: 2001/2000/1999 ->", [held("price_below", {**P, "price": 2000}, m(v, None)) for v in (2001, 2000, 1999)])
print("price_above 2000 market: 1999/2000/2001 ->", [held("price_above", {**P, "price": 2000, "field": "market"}, m(None, v)) for v in (1999, 2000, 2001)])
print("z_below -2: -1.99/-2.0/-2.01/None ->", [held("z_below", {**P, "z": -2}, m(1, 1, z)) for z in (-1.99, -2.0, -2.01, None)])
print("no sku_latest row (item not listed) ->", held("price_below", {**P, "price": 2000}, r.UserState(market={})), "; listed, no market price ->", held("price_above", {**P, "price": 1, "field": "market"}, m(5, None)))
o = lambda p, c: r.UserState(market={}, opportunities=(r.Opp("k", "dip", 5, "T", 111, 111, 1, 1, 1, 2, p, c),))
print("opportunity min 10000 / 0.6: (9999,.9) (10000,.6) (10000,.59) ->", [held("opportunity", {"min_profit": 10000, "min_confidence": 0.6}, o(p, c)) for p, c in ((9999, .9), (10000, .6), (10000, .59))])
pos = lambda liq, reg=None, cost=10000: r.UserState(market={}, positions=(r.Position(111, 1, 5, "T", 5, cost, liq, reg, None),))
print("position gain 20: 11999/12000 ->", [sorted(r.conditions(r.Rule(1, 1, "position", {"gain_pct": 20}), pos(v))) for v in (11999, 12000)])
print("position loss 10: 9001/9000 ->", [sorted(r.conditions(r.Rule(1, 1, "position", {"loss_pct": 10}), pos(v))) for v in (9001, 9000)])
print("position no price / cost 0 / falling ->", sorted(r.conditions(r.Rule(1, 1, "position", {"gain_pct": 0, "loss_pct": 0, "falling": True}), pos(None))), sorted(r.conditions(r.Rule(1, 1, "position", {"gain_pct": 0}), pos(5, cost=0))), sorted(r.conditions(r.Rule(1, 1, "position", {"falling": True}), pos(None, "falling"))))
for bad in ({**P, "price": 0}, {**P, "price": 1.5}, {**P, "price": True}, {"house_id": 112, "sku_id": 1, "price": 5}, {**P, "price": 5, "note": "x" * 201}):
    try:
        r.validate("price_below", bad, (111, 114, 117)); print("accepted", bad)
    except r.RuleError as e:
        print("rejected:", str(e)[:60])
print("house_id 111.0 stored as", r.validate("price_below", {"house_id": 111.0, "sku_id": 1, "price": 5}, (111,))["house_id"])
