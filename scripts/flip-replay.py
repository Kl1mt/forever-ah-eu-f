"""Replay of the flip planner's resale price rule on the dev dataset (spec 07 section 2
step 1). Not part of the app and not the backtest (P16): a quick measurement.

    cd backend && uv run python ../scripts/flip-replay.py     # needs data/export/dev

One signal per sku and realm day: the first hour the cheapest listing of the buy house
(`min_price`) is at or below the balanced limit for the resale price `s`. `fv` is the
median of the covered days before that day (three or more). Three rules for `s`: `fv`,
min(`fv`, median of the last 24 hours), min(those, the market price now). Outcome: the
median market price of the sell house over the next 24 hours (20 or more hours known),
after the cut, against the listing's price. No depth, no selling time.
Columns: price_held = that median is at least 97% of `s`; profitable = return above 0;
meets15 = return of 15% or more; roi_sale = the same with the estimated sale price."""
import polars as pl, sys
D="../data/export/dev/"
h=pl.read_parquet(D+"sku_hour.parquet").select("house_id","sku_id","ts","min_price","mkt_price","qty","sold_qty","sold_value","sold_certain_qty").filter(pl.col("mkt_price")>0)
d=pl.read_parquet(D+"sku_day.parquet").filter((pl.col("n_snapshots")>=12)&(pl.col("median_mkt")>0)).select("house_id","sku_id","day","median_mkt")
h=h.with_columns(day=pl.col("ts").dt.convert_time_zone("Europe/Paris").dt.date(), hr=pl.col("ts").dt.truncate("1h"))
# fv as of each day: median of covered days strictly before it (up to 6), >=3
days=h.select("house_id","sku_id","day").unique()
fv=(days.join(d,on=["house_id","sku_id"],suffix="_d").filter((pl.col("day_d")<pl.col("day"))&(pl.col("day_d")>=pl.col("day")-pl.duration(days=6)))
    .group_by("house_id","sku_id","day").agg(fv=pl.col("median_mkt").median(),nd=pl.len()).filter(pl.col("nd")>=3))
h=h.sort("house_id","sku_id","hr")
h=h.with_columns(
  level=pl.col("mkt_price").rolling_median_by("hr","24h").over("house_id","sku_id"),
  # forward 24h outcomes (hours t+1..t+24)
)
fwd=h.select("house_id","sku_id",hr=pl.col("hr"),m=pl.col("mkt_price"),sq=pl.col("sold_qty"),sv=pl.col("sold_value"),sc=pl.col("sold_certain_qty"))
def outcome(sig, sell_house):
    j=sig.join(fwd.filter(pl.col("house_id")==sell_house).drop("house_id"),on="sku_id").filter((pl.col("hr_right")>pl.col("hr"))&(pl.col("hr_right")<=pl.col("hr")+pl.duration(hours=24)))
    return j.group_by("sku_id","hr").agg(n=pl.len(),fmed=pl.col("m").median(),fmax=pl.col("m").max(),fsold=pl.col("sq").sum(),fval=pl.col("sv").sum(),fcert=pl.col("sc").sum(),
        hrs_at=(pl.col("m")>=pl.col("s").first()).sum()).filter(pl.col("n")>=20)
def report(name, buy_house, sell_house, cut, capped):
    b=h.filter(pl.col("house_id")==buy_house).select("sku_id","hr","day",buy=pl.col("min_price"),bqty="qty")
    s=h.filter(pl.col("house_id")==sell_house).join(fv,on=["house_id","sku_id","day"]).select("sku_id","hr","fv","level",mnow="mkt_price")
    x=b.join(s,on=["sku_id","hr"]).with_columns(s={0:pl.col("fv"),1:pl.min_horizontal("fv","level"),2:pl.min_horizontal("fv","level","mnow")}[capped])
    x=x.with_columns(limit=(pl.col("s")*(1-cut)/1.15)).filter(pl.col("buy")<=pl.col("limit"))
    x=x.sort("hr").group_by("sku_id","day",maintain_order=True).first()   # first signal of the day per sku
    o=x.join(outcome(x.select("sku_id","hr","s"),sell_house),on=["sku_id","hr"])
    o=o.with_columns(hold=pl.col("fmed")/pl.col("s"), roi_med=pl.col("fmed")*(1-cut)/pl.col("buy")-1,
        avg_sale=pl.col("fval")/pl.col("fsold"), ).with_columns(sale_vs_s=pl.col("avg_sale")/pl.col("s"), roi_sale=pl.col("avg_sale")*(1-cut)/pl.col("buy")-1)
    r=o.group_by("day").agg(signals=pl.len(), plan_roi=((pl.col("s")*(1-cut)/pl.col("buy")-1).median()).round(2),
        hold_med=pl.col("hold").median().round(2), held=(pl.col("hold")>=0.97).mean().round(2),
        roi_at_next24_med=pl.col("roi_med").median().round(2), profitable=(pl.col("roi_med")>0).mean().round(2), meets15=(pl.col("roi_med")>=0.15).mean().round(2),
        sale_vs_plan=pl.col("sale_vs_s").median().round(2), roi_at_avg_sale=pl.col("roi_sale").median().round(2), hrs_at_plan=pl.col("hrs_at").median()).sort("day")
    tot=o.select(pl.lit(name).alias("rule"),signals=pl.len(), plan_roi=((pl.col("s")*(1-cut)/pl.col("buy")-1).median()).round(2), price_held=(pl.col("hold")>=0.97).mean().round(2), profitable=(pl.col("roi_med")>0).mean().round(2), meets15=(pl.col("roi_med")>=0.15).mean().round(2), roi_med=pl.col("roi_med").median().round(2), roi_p10=pl.col("roi_med").quantile(0.1).round(2), roi_sale=pl.col("roi_sale").median().round(2))
    return tot
pl.Config.set_tbl_cols(20); pl.Config.set_tbl_width_chars(250); pl.Config.set_tbl_hide_dataframe_shape(True); pl.Config.set_fmt_str_lengths(40); pl.Config.set_tbl_rows(20)
out=[]
for capped,tag in ((0,"fv only (old)"),(1,"min(fv, 24h)"),(2,"min(fv, 24h, now)")):
    out.append(report(f"route 111->117: {tag}",111,117,0.15,capped))
    out.append(report(f"route 117->111: {tag}",117,111,0.05,capped))
    out.append(report(f"dip 111: {tag}",111,111,0.05,capped))
    out.append(report(f"dip 114: {tag}",114,114,0.05,capped))
print(pl.concat(out).sort("rule"))
