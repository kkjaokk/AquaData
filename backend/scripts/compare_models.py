import argparse
import csv
import time

from app.services.model_comparison import ALL_MODELS, run_comparison
from app.services.simulation import BASE_TIME_S, SCENARIOS

COLUMNS = [
    ("cenario", "Cenário"),
    ("tecnica", "Técnica"),
    ("mae_s", "MAE teste (s)"),
    ("mape_pct", "MAPE teste (%)"),
    ("vies_proximo_s", "Viés próx. (s)"),
    ("erro_proximo_s", "Erro próx. (s)"),
    ("rl_melhor_pct", "RL com MAE menor (%)"),
]


def _round(value, digits):
    return None if value is None else round(value, digits)


def summarize(result) -> list[dict]:
    rows = []
    for kind, model in result.models.items():
        share = result.share_linear_better(kind)
        rows.append(
            {
                "cenario": result.scenario.label,
                "tecnica": model.label,
                "mae_s": _round(model.mean_mae_s, 2),
                "mape_pct": _round(model.mean_mape_pct, 2),
                "vies_proximo_s": _round(model.next_bias_s, 2),
                "erro_proximo_s": _round(model.next_mae_s, 2),
                "rl_melhor_pct": None if share is None else round(share * 100, 1),
            }
        )
    return rows


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        if value == 0:
            value = 0.0  # evita "-0" quando o arredondamento dá −0,0
        return f"{value:g}".replace(".", ",")
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Comparação da RL com outras técnicas")
    parser.add_argument("--series", type=int, default=1000, help="séries por cenário")
    parser.add_argument("--seed", type=int, default=2026, help="semente (resultado reproduzível)")
    parser.add_argument("--csv", help="caminho de um arquivo CSV para salvar a tabela")
    args = parser.parse_args()

    print(
        f"Comparando {len(ALL_MODELS)} técnicas em {args.series} séries por cenário "
        f"(semente {args.seed}, tempo inicial {BASE_TIME_S:g} s)...\n"
    )
    rows = []
    for index, scenario in enumerate(SCENARIOS):
        start = time.perf_counter()
        # mesma semente por cenário do estudo do AQ-21: as séries são as mesmas
        result = run_comparison(scenario, args.series, args.seed + index)
        rows.extend(summarize(result))
        print(f"  {scenario.label}: {time.perf_counter() - start:.1f} s")

    print()
    print("| " + " | ".join(title for _, title in COLUMNS) + " |")
    print("|" + "---|" * len(COLUMNS))
    for row in rows:
        print("| " + " | ".join(_fmt(row[key]) for key, _ in COLUMNS) + " |")

    print(
        "\nViés próx. = média de (previsto − verdadeiro) no registro seguinte como treino "
        "(negativo = otimista); Erro próx. = erro absoluto médio nesse registro; "
        "RL com MAE menor = séries em que a Regressão Linear errou menos no teste "
        "que a técnica da linha."
    )

    if args.csv:
        # padrão brasileiro: ";" separa colunas e "," separa decimais; utf-8-sig para o Excel
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file, delimiter=";")
            writer.writerow([title for _, title in COLUMNS])
            for row in rows:
                writer.writerow(["" if row[key] is None else _fmt(row[key]) for key, _ in COLUMNS])
        print(f"\nTabela salva em {args.csv}")


if __name__ == "__main__":
    main()