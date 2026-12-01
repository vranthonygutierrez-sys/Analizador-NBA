import csv
import os
from datetime import datetime, timezone
import requests

ODDS_KEY = os.environ["ODDS_KEY"]
BDL_KEY = os.environ["BDL_KEY"]


def prob_implicita(cuota):
    try:
        c = float(cuota)
        return round((1.0 / c) * 100, 1) if c > 1 else None
    except (TypeError, ValueError):
        return None


def obtener_ultimos_juegos(headers, equipos_map, nombre_equipo):
    team_id = equipos_map.get(nombre_equipo)
    if not team_id:
        return [], 0.0, 0.0
    r = requests.get(
        "https://api.balldontlie.io/v1/games",
        headers=headers,
        params={"team_ids[]": team_id, "per_page": 25},
        timeout=20,
    )
    if r.status_code != 200:
        return [], 0.0, 0.0
    juegos = [j for j in r.json().get("data", []) if j.get("status") == "Final"][-5:]
    a_favor, en_contra, resumen = [], [], []
    for j in juegos:
        vis_id = j["visitor_team"]["id"]
        vis_pts = j["visitor_team_score"]
        loc_pts = j["home_team_score"]
        if vis_id == team_id:
            a_favor.append(vis_pts)
            en_contra.append(loc_pts)
        else:
            a_favor.append(loc_pts)
            en_contra.append(vis_pts)
        resumen.append(
            f"{j['visitor_team']['abbreviation']} {vis_pts}-{loc_pts} {j['home_team']['abbreviation']}"
        )
    prom_pf = round(sum(a_favor) / len(a_favor), 1) if a_favor else 0.0
    prom_pc = round(sum(en_contra) / len(en_contra), 1) if en_contra else 0.0
    return resumen, prom_pf, prom_pc


def extraer_mercados(bookmakers, visita, local):
    h2h_v = h2h_l = spread_v = spread_l = linea_spread = total_linea = None
    casa_usada = ""
    for casa in bookmakers:
        mercados = {m["key"]: m["outcomes"] for m in casa.get("markets", [])}
        if "h2h" in mercados and not casa_usada:
            casa_usada = casa.get("title", "")
            for o in mercados["h2h"]:
                if o["name"] == visita:
                    h2h_v = o.get("price")
                elif o["name"] == local:
                    h2h_l = o.get("price")
        if "spreads" in mercados and linea_spread is None:
            for o in mercados["spreads"]:
                if o["name"] == visita:
                    spread_v = o.get("price")
                    linea_spread = o.get("point")
                elif o["name"] == local:
                    spread_l = o.get("price")
        if "totals" in mercados and total_linea is None:
            for o in mercados["totals"]:
                if o.get("point") is not None:
                    total_linea = o.get("point")
                    break
    return casa_usada, h2h_v, h2h_l, linea_spread, spread_v, spread_l, total_linea


def main():
    ahora = datetime.now(timezone.utc).isoformat()
    odds_r = requests.get(
        "https://api.the-odds-api.com/v4/sports/basketball_nba/odds",
        params={
            "apiKey": ODDS_KEY,
            "regions": "us",
            "markets": "h2h,spreads,totals",
            "oddsFormat": "decimal",
        },
        timeout=20,
    )
    odds_r.raise_for_status()
    partidos = odds_r.json()

    headers = {"Authorization": BDL_KEY}
    eq_r = requests.get(
        "https://api.balldontlie.io/v1/teams", headers=headers, timeout=20
    )
    eq_r.raise_for_status()
    equipos_map = {e["full_name"]: e["id"] for e in eq_r.json().get("data", [])}

    archivo_csv = "historial_nba.csv"
    existe = os.path.exists(archivo_csv)
    campos = [
        "fecha_utc",
        "inicio_partido",
        "partido",
        "casa",
        "cuota_visita",
        "prob_visita",
        "cuota_local",
        "prob_local",
        "linea_spread_visita",
        "cuota_spread_visita",
        "cuota_spread_local",
        "total_puntos",
        "prom_pf_visita",
        "prom_pc_visita",
        "prom_pf_local",
        "prom_pc_local",
        "proy_puntos_visita",
        "proy_puntos_local",
    ]

    with open(archivo_csv, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        if not existe:
            writer.writeheader()

        for p in partidos[:10]:
            visita = p["away_team"]
            local = p["home_team"]
            casa, h2h_v, h2h_l, sp_linea, sp_v, sp_l, tot = extraer_mercados(
                p.get("bookmakers", []), visita, local
            )
            res_v, pf_v, pc_v = obtener_ultimos_juegos(headers, equipos_map, visita)
            res_l, pf_l, pc_l = obtener_ultimos_juegos(headers, equipos_map, local)

            proy_v = round(((pf_v + pc_l) / 2), 1) if (pf_v and pc_l) else None
            proy_l = round(((pf_l + pc_v) / 2), 1) if (pf_l and pc_v) else None

            fila = {
                "fecha_utc": ahora,
                "inicio_partido": p.get("commence_time", ""),
                "partido": f"{visita} @ {local}",
                "casa": casa,
                "cuota_visita": h2h_v,
                "prob_visita": prob_implicita(h2h_v),
                "cuota_local": h2h_l,
                "prob_local": prob_implicita(h2h_l),
                "linea_spread_visita": sp_linea,
                "cuota_spread_visita": sp_v,
                "cuota_spread_local": sp_l,
                "total_puntos": tot,
                "prom_pf_visita": pf_v,
                "prom_pc_visita": pc_v,
                "prom_pf_local": pf_l,
                "prom_pc_local": pc_l,
                "proy_puntos_visita": proy_v,
                "proy_puntos_local": proy_l,
            }
            writer.writerow(fila)

            print(f"\n=== {visita} @ {local} ({casa}) ===")
            print(
                f"Moneyline: {visita} {h2h_v} ({fila['prob_visita']}%) | {local} {h2h_l} ({fila['prob_local']}%)"
            )
            print(
                f"Handicap ({visita}): {sp_linea} (cuota {sp_v}) | {local} (cuota {sp_l})"
            )
            print(
                f"Total partido: {tot} | Proy. puntos aprox: {visita} ~{proy_v} pts vs {local} ~{proy_l} pts"
            )
            print(f"Ultimos 5 {visita}: {' | '.join(res_v)}")
            print(f"Ultimos 5 {local}: {' | '.join(res_l)}")


if __name__ == "__main__":
    main()
