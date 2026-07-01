#!/usr/bin/env python3
import argparse
import csv
import json
from pathlib import Path


def parse_args():
    p = argparse.ArgumentParser(description='Планирование миссий БАС с Big Data-поддержкой и выявлением аномалий роста культур')
    p.add_argument('--zones', default='../data/field_zones_bigdata.csv', help='CSV с зонами поля и Big Data-показателями')
    p.add_argument('--missions', default='../data/mission_candidates.csv', help='CSV с кандидатами миссий')
    p.add_argument('--output-dir', default='results', help='Каталог результатов')
    return p.parse_args()


def read_csv(path: Path):
    with path.open('r', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def flt(row, key):
    return float(row[key])


def anomaly_class(score):
    if score >= 0.70:
        return 'выраженная аномалия роста'
    if score >= 0.45:
        return 'умеренная аномалия роста'
    return 'стабильная зона'


def mission_priority(score):
    if score >= 0.72:
        return 'высокий'
    if score >= 0.50:
        return 'средний'
    return 'низкий'


def recommendation(priority, anomaly_label):
    if priority == 'высокий':
        return 'Назначить первоочередную миссию БАС и провести детализированное обследование зоны'
    if anomaly_label == 'умеренная аномалия роста':
        return 'Запланировать повторный облёт в ближайшем окне и проверить развитие отклонения'
    return 'Продолжать плановый мониторинг и использовать зону как часть базового маршрутного покрытия'


def integrate(zones, missions):
    mission_map = {m['zone_id']: m for m in missions}
    rows = []
    for z in zones:
        m = mission_map.get(z['zone_id'])
        if not m:
            continue
        current_ndvi = flt(z, 'current_ndvi')
        historical_ndvi = flt(z, 'historical_ndvi')
        growth_rate = flt(z, 'growth_rate')
        soil_moisture = flt(z, 'soil_moisture')
        temp_signal = flt(z, 'temp_signal')
        stress_events = flt(z, 'stress_events_count')
        coverage = flt(m, 'coverage_quality')
        route_eff = flt(m, 'route_efficiency')
        urgency = flt(m, 'urgency_window_h')
        duration = flt(m, 'estimated_duration_min')

        ndvi_drop = max(0.0, historical_ndvi - current_ndvi)
        growth_penalty = max(0.0, -growth_rate)
        moisture_penalty = max(0.0, (36.0 - soil_moisture) / 36.0)
        temp_penalty = max(0.0, abs(temp_signal - 26.0) / 10.0)
        stress_score = min(stress_events / 4.0, 1.0)
        anomaly_score = 0.34 * ndvi_drop + 0.20 * growth_penalty + 0.16 * moisture_penalty + 0.12 * temp_penalty + 0.18 * stress_score
        anomaly_score = round(min(max(anomaly_score, 0.0), 1.0), 4)

        route_score = 0.55 * coverage + 0.45 * route_eff
        urgency_score = min(24.0 / urgency, 1.0) if urgency > 0 else 1.0
        duration_penalty = min(duration / 20.0, 1.0) * 0.08
        mission_score = 0.52 * anomaly_score + 0.28 * urgency_score + 0.20 * route_score - duration_penalty
        mission_score = round(min(max(mission_score, 0.0), 1.0), 4)

        anomaly_label = anomaly_class(anomaly_score)
        priority = mission_priority(mission_score)
        rows.append({
            'zone_id': z['zone_id'],
            'lat': flt(z, 'lat'),
            'lon': flt(z, 'lon'),
            'mission_id': m['mission_id'],
            'current_ndvi': current_ndvi,
            'historical_ndvi': historical_ndvi,
            'growth_rate': growth_rate,
            'soil_moisture': soil_moisture,
            'temp_signal': temp_signal,
            'stress_events_count': int(stress_events),
            'coverage_quality': coverage,
            'route_efficiency': route_eff,
            'urgency_window_h': urgency,
            'anomaly_score': anomaly_score,
            'anomaly_label': anomaly_label,
            'mission_priority_score': mission_score,
            'mission_priority': priority,
            'recommendation': recommendation(priority, anomaly_label)
        })
    rows.sort(key=lambda r: r['mission_priority_score'], reverse=True)
    return rows


def write_csv(rows, out_path: Path):
    if not rows:
        return
    with out_path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_json(rows, out_path: Path):
    payload = {
        'project': 'ГИС-система пространственного планирования миссий БАС',
        'features': [
            {
                'zone_id': r['zone_id'],
                'lat': r['lat'],
                'lon': r['lon'],
                'mission_id': r['mission_id'],
                'anomaly_score': r['anomaly_score'],
                'anomaly_label': r['anomaly_label'],
                'mission_priority_score': r['mission_priority_score'],
                'mission_priority': r['mission_priority'],
                'recommendation': r['recommendation']
            }
            for r in rows
        ]
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def write_summary(rows, out_path: Path):
    summary = {
        'zones_total': len(rows),
        'high_priority_missions': sum(1 for r in rows if r['mission_priority'] == 'высокий'),
        'medium_priority_missions': sum(1 for r in rows if r['mission_priority'] == 'средний'),
        'low_priority_missions': sum(1 for r in rows if r['mission_priority'] == 'низкий'),
        'mean_anomaly_score': round(sum(r['anomaly_score'] for r in rows) / len(rows), 4) if rows else 0,
        'mean_mission_priority_score': round(sum(r['mission_priority_score'] for r in rows) / len(rows), 4) if rows else 0
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    args = parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = integrate(read_csv(Path(args.zones)), read_csv(Path(args.missions)))
    write_csv(rows, out_dir / 'mission_priority_analysis.csv')
    write_json(rows, out_dir / 'mission_priority_layers.json')
    write_summary(rows, out_dir / 'planning_summary.json')
    print('Готово')
    print(f'Проанализировано зон: {len(rows)}')
    print(f'Результаты сохранены в: {out_dir.resolve()}')


if __name__ == '__main__':
    main()
