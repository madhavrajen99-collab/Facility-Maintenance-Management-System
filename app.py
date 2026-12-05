from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from cmms.operations import (load_tables, reliability_metrics, sla_view, compliance_tracking, recommend_pm,
                             dispatch_work_orders, spare_parts_policy, vendor_scorecards, draft_work_order, resolve_parts,
                             five_why, monthly_report, capital_recommendations, what_if, audit, update_work_order, ROOT, DATA, OUTPUT, LOGS)
from cmms.modeling import predict_asset
from cmms.hierarchy import build_hierarchy, get_critical_path, rollup_metrics

st.set_page_config(page_title='Facilities CMMS', page_icon='🏢', layout='wide')
st.title('Facilities Maintenance Operations')
st.caption('Sample CMMS, reliability analytics, and condition monitoring • synthetic demo data')

try:
    tables = load_tables()
except Exception as exc:
    st.error(f'Could not load sample data: {exc}')
    st.info('Run scripts/bootstrap.py from the project environment, then refresh this page.')
    st.stop()

facilities, assets, wos = tables['facilities'], tables['assets'], tables['work_orders']
sensors, schedules, parts = tables['sensor_data'], tables['maintenance_schedules'], tables['spare_parts']
vendors, techs, contracts, comp_items = tables['vendors'], tables['technicians'], tables['contracts'], tables['compliance_items']
pred_path = OUTPUT / 'asset_predictions.csv'
predictions = pd.read_csv(pred_path) if pred_path.exists() else pd.DataFrame()
metrics_path = OUTPUT / 'evaluation_metrics.json'
metrics = json.loads(metrics_path.read_text(encoding='utf-8')) if metrics_path.exists() else {}
rel = pd.read_csv(OUTPUT / 'reliability_metrics.csv') if (OUTPUT / 'reliability_metrics.csv').exists() else reliability_metrics(assets, wos, schedules)
sla = sla_view(wos)
compliance = compliance_tracking(comp_items)
pm = pd.read_csv(OUTPUT / 'pm_schedule.csv') if (OUTPUT / 'pm_schedule.csv').exists() else recommend_pm(assets, schedules, predictions, techs)
dispatch = pd.read_csv(OUTPUT / 'dispatch_plan.csv') if (OUTPUT / 'dispatch_plan.csv').exists() else dispatch_work_orders(wos, assets, techs)
parts_policy = pd.read_csv(OUTPUT / 'spare_parts_policy.csv') if (OUTPUT / 'spare_parts_policy.csv').exists() else spare_parts_policy(parts, assets, wos)
vendor_scores = pd.read_csv(OUTPUT / 'vendor_scorecards.csv') if (OUTPUT / 'vendor_scorecards.csv').exists() else vendor_scorecards(vendors, contracts, wos)

ROLE_SCOPES = {
    'Technician': ['Dashboard', 'Assets', 'Asset Detail', 'Work Orders', 'Sensor Monitoring', 'Failure Prediction', 'RUL'],
    'Facility Manager': ['Dashboard', 'Facilities', 'Assets', 'Asset Detail', 'Work Orders', 'PM Schedule', 'Sensor Monitoring', 'Failure Prediction', 'RUL', 'Technicians', 'Spare Parts', 'Vendors', 'Compliance', 'Analytics', 'Reports'],
    'Regional Manager': ['Dashboard', 'Facilities', 'Assets', 'Asset Detail', 'Work Orders', 'PM Schedule', 'Sensor Monitoring', 'Failure Prediction', 'RUL', 'Technicians', 'Spare Parts', 'Vendors', 'Compliance', 'Analytics', 'Reports'],
    'Ops Lead': ['Dashboard', 'Facilities', 'Assets', 'Asset Detail', 'Work Orders', 'PM Schedule', 'Sensor Monitoring', 'Failure Prediction', 'RUL', 'Technicians', 'Spare Parts', 'Vendors', 'Compliance', 'Analytics', 'Reports'],
    'Compliance Officer': ['Compliance'],
    'Admin': ['Dashboard', 'Facilities', 'Assets', 'Asset Detail', 'Work Orders', 'PM Schedule', 'Sensor Monitoring', 'Failure Prediction', 'RUL', 'Technicians', 'Spare Parts', 'Vendors', 'Compliance', 'Analytics', 'Reports', 'Admin'],
}
all_tab_names = ['Dashboard', 'Facilities', 'Assets', 'Asset Detail', 'Work Orders', 'PM Schedule', 'Sensor Monitoring',
                 'Failure Prediction', 'RUL', 'Technicians', 'Spare Parts', 'Vendors', 'Compliance', 'Analytics', 'Reports', 'Admin']

with st.sidebar:
    st.header('Workspace')
    role = st.selectbox('Role view', list(ROLE_SCOPES), index=5)
    if role == 'Technician':
        actor = st.selectbox('Technician account', techs.tech_id.tolist(), index=0)
        site = techs.loc[techs.tech_id == actor, 'facility_id'].iloc[0]
        selected_region = facilities.loc[facilities.facility_id == site, 'region'].iloc[0]
    elif role == 'Facility Manager':
        site = st.selectbox('Managed site', facilities.facility_id.tolist(), index=0)
        selected_region = facilities.loc[facilities.facility_id == site, 'region'].iloc[0]
        actor = 'FACILITY_MANAGER'
    elif role == 'Regional Manager':
        selected_region = st.selectbox('Managed region', sorted(facilities.region.unique()))
        site = ''
        actor = 'REGIONAL_MANAGER'
    else:
        selected_region = 'All'
        site = ''
        actor = role.upper().replace(' ', '_')
    st.caption('Demo role views are UI filters; production access requires identity-backed authorization.')

if role == 'Technician':
    scoped_facilities = facilities[facilities.facility_id == site]
    scoped_assets = assets[assets.facility_id == site]
    scoped_wos = wos[wos.assigned_tech_id == actor]
elif role == 'Facility Manager':
    scoped_facilities = facilities[facilities.facility_id == site]
    scoped_assets = assets[assets.facility_id == site]
    scoped_wos = wos[wos.asset_id.isin(scoped_assets.asset_id)]
elif role == 'Regional Manager':
    scoped_facilities = facilities[facilities.region == selected_region]
    scoped_assets = assets[assets.facility_id.isin(scoped_facilities.facility_id)]
    scoped_wos = wos[wos.asset_id.isin(scoped_assets.asset_id)]
else:
    scoped_facilities, scoped_assets, scoped_wos = facilities, assets, wos
scoped_ids = set(scoped_assets.asset_id)
scoped_sensors = sensors[sensors.asset_id.isin(scoped_ids)]
scoped_rel = rel[rel.asset_id.isin(scoped_ids)]
scoped_pred = predictions[predictions.asset_id.isin(scoped_ids)] if not predictions.empty else predictions
scoped_comp = compliance[compliance.facility_id.isin(scoped_facilities.facility_id)]
shown_tabs = ROLE_SCOPES[role]
tab_widgets = st.tabs(shown_tabs)


def metric(label, value, help_text=None):
    st.metric(label, value, help=help_text)


def persist_work_orders(frame: pd.DataFrame):
    frame.to_csv(DATA / 'work_orders.csv', index=False)
    try:
        from sqlalchemy import create_engine
        eng = create_engine(f'sqlite:///{(DATA / "cmms.db").as_posix()}')
        frame.to_sql('work_orders', eng, if_exists='replace', index=False)
        eng.dispose()
    except Exception:
        pass


for tab, tab_name in zip(tab_widgets, shown_tabs):
    with tab:
        if tab_name == 'Dashboard':
            m1, m2, m3, m4, m5, m6 = st.columns(6)
            m1.metric('Assets', f'{len(scoped_assets):,}')
            uptime_proxy = 100 - min(99, scoped_rel.downtime_hours.sum() / max(1, len(scoped_assets) * 24 * 365) * 100)
            m2.metric('Uptime proxy', f'{uptime_proxy:.2f}%')
            m3.metric('MTTR', f"{scoped_rel.mttr_hours.mean():.1f} h")
            m4.metric('MTBF proxy', f"{scoped_rel.mtbf_hours.mean():,.0f} h")
            m5.metric('PM compliance', f"{scoped_rel.pm_compliance_pct.mean():.1f}%")
            m6.metric('Open work orders', f"{int((~sla[sla.asset_id.isin(scoped_ids)].status.isin(['Completed','Closed'])).sum()):,}")
            left, right = st.columns(2)
            with left:
                timeline = wos[wos.asset_id.isin(scoped_ids)].copy()
                timeline['month'] = pd.to_datetime(timeline.created_at).dt.to_period('M').astype(str)
                monthly = timeline.groupby(['month', 'type']).size().reset_index(name='Work orders')
                st.plotly_chart(px.area(monthly, x='month', y='Work orders', color='type', title='Work order volume by month'), use_container_width=True)
            with right:
                st.plotly_chart(px.histogram(scoped_rel, x='criticality', y='downtime_hours', color='criticality', title='Downtime by asset criticality'), use_container_width=True)
            st.subheader('Latest portfolio briefing')
            report_path = ROOT / 'reports' / 'monthly_facility_report.md'
            if report_path.exists(): st.markdown(report_path.read_text(encoding='utf-8'))
            else: st.info('Generate the monthly report from the Reports tab.')
        elif tab_name == 'Facilities':
            st.subheader('Facility hierarchy and health')
            site_stats = scoped_assets.groupby('facility_id').agg(assets=('asset_id', 'count'), asset_value=('cost', 'sum')).reset_index().merge(scoped_facilities, on='facility_id', how='left')
            downt = scoped_rel.groupby('asset_id').downtime_hours.sum().reset_index().merge(scoped_assets[['asset_id','facility_id']], on='asset_id').groupby('facility_id').downtime_hours.sum()
            site_stats['downtime_hours'] = site_stats.facility_id.map(downt).fillna(0)
            st.dataframe(site_stats, use_container_width=True, hide_index=True)
            if not scoped_assets.empty:
                graph = build_hierarchy(facilities, assets)
                chosen_fac = st.selectbox('Drill into site', scoped_facilities.facility_id.tolist())
                st.dataframe(rollup_metrics(graph, wos).query('node_id == @chosen_fac'), use_container_width=True, hide_index=True)
        elif tab_name == 'Assets':
            st.subheader('Asset register')
            q = st.text_input('Search asset, type, or location', key='asset_search')
            type_filter = st.multiselect('Asset types', sorted(scoped_assets.type.unique()), default=[])
            frame = scoped_assets.copy()
            if q: frame = frame[frame.astype(str).apply(lambda c: c.str.contains(q, case=False, na=False)).any(axis=1)]
            if type_filter: frame = frame[frame.type.isin(type_filter)]
            if not scoped_pred.empty: frame = frame.merge(scoped_pred[['asset_id','failure_probability','predicted_rul_days']], on='asset_id', how='left')
            st.dataframe(frame, use_container_width=True, hide_index=True)
            st.download_button('Download visible assets CSV', frame.to_csv(index=False), 'assets_view.csv', 'text/csv')
        elif tab_name == 'Asset Detail':
            if scoped_assets.empty: st.info('No assets are visible for this role/site.')
            else:
                asset_id = st.selectbox('Asset', scoped_assets.asset_id.tolist())
                a = scoped_assets.loc[scoped_assets.asset_id == asset_id].iloc[0]
                st.subheader(f"{a.asset_id} • {a['name']}")
                st.json(a.to_dict())
                with st.expander('Hierarchy path'):
                    graph = build_hierarchy(facilities, assets)
                    st.write(' → '.join(graph.nodes[n].get('label', n) for n in get_critical_path(graph, asset_id)))
                hist = scoped_sensors[scoped_sensors.asset_id == asset_id].sort_values('timestamp')
                latest_sensor = hist.tail(1).iloc[0].to_dict() if not hist.empty else None
                current_prediction = predict_asset(a.to_dict(), latest_sensor)
                st.metric('Current failure estimate', f"{current_prediction['failure_probability']:.0%}", help=f"{current_prediction['method']}; sensor history: {'available' if current_prediction['has_sensor_history'] else 'none'}")
                st.metric('Estimated RUL', f"{current_prediction['predicted_rul_days']:.0f} days")
                if not hist.empty:
                    st.plotly_chart(px.line(hist, x='timestamp', y=['temperature_c','vibration_mm_s','pressure_bar','current_a'], title='Sensor history'), use_container_width=True)
                st.dataframe(scoped_wos[scoped_wos.asset_id == asset_id].sort_values('created_at', ascending=False).head(30), use_container_width=True, hide_index=True)
                drivers = OUTPUT / 'shap_asset_drivers.csv'
                if drivers.exists(): st.dataframe(pd.read_csv(drivers).query('asset_id == @asset_id').head(5), use_container_width=True, hide_index=True)
                if st.button('Draft diagnostic work order', key='draft_asset'):
                    probability = float(scoped_pred.loc[scoped_pred.asset_id == asset_id, 'failure_probability'].iloc[0]) if not scoped_pred.empty and asset_id in set(scoped_pred.asset_id) else .15
                    rul = float(scoped_pred.loc[scoped_pred.asset_id == asset_id, 'predicted_rul_days'].iloc[0]) if not scoped_pred.empty and asset_id in set(scoped_pred.asset_id) else 90
                    summary = hist.tail(1)[['temperature_c','vibration_mm_s','pressure_bar','current_a']].to_dict('records') if not hist.empty else []
                    draft = draft_work_order(a, 'review recent trend and inspect the reported operating condition', probability, rul, str(summary), resolve_parts(a.type, parts))
                    st.markdown(draft)
                    (OUTPUT / f'work_order_{asset_id}_{datetime.now():%Y%m%d}.md').write_text(draft, encoding='utf-8')
        elif tab_name == 'Work Orders':
            st.subheader('Work order queue and SLA clock')
            status_filter = st.multiselect('Status', sorted(scoped_wos.status.unique()), default=[])
            view = scoped_wos.copy()
            if status_filter: view = view[view.status.isin(status_filter)]
            view = sla_view(view)
            st.dataframe(view.sort_values(['sla_breached','created_at'], ascending=[False, False]), use_container_width=True, hide_index=True)
            st.download_button('Export work orders', view.to_csv(index=False), 'work_orders_view.csv', 'text/csv')
            with st.expander('Create a work order'):
                with st.form('new_work_order'):
                    new_asset = st.selectbox('Asset', scoped_assets.asset_id.tolist()) if not scoped_assets.empty else None
                    new_type = st.selectbox('Type', ['Preventive','Corrective','Emergency','Inspection','Calibration'])
                    new_priority = st.selectbox('Priority', ['P1','P2','P3','P4'])
                    description = st.text_area('Symptoms / task')
                    submit = st.form_submit_button('Create')
                if submit and new_asset:
                    max_wo_num = int(pd.to_numeric(wos.wo_id.str.extract(r'(\d+)$')[0], errors='coerce').max())
                    row = {'wo_id': f'WO{max_wo_num + 1:05d}', 'asset_id': new_asset,
                           'type': new_type, 'priority': new_priority, 'status': 'Open', 'created_at': datetime.now().isoformat(timespec='minutes'),
                           'assigned_tech_id': '', 'started_at': '', 'completed_at': '', 'cost': 0, 'downtime_hours': 0,
                           'description': description, 'resolution_notes': '', 'failure_event': False, 'vendor_id': ''}
                    persist_work_orders(pd.concat([wos, pd.DataFrame([row])], ignore_index=True))
                    audit('create_work_order', actor, row)
                    st.success(f"Created {row['wo_id']}. Refresh to see it in the list.")
            with st.expander('Close or edit a work order'):
                if not scoped_wos.empty:
                    chosen_wo = st.selectbox('Work order', scoped_wos.wo_id.tolist())
                    selected = scoped_wos.loc[scoped_wos.wo_id == chosen_wo].iloc[0]
                    if selected.status == 'Closed':
                        st.warning('Closed work orders are locked. Reopen through an authorized supervisor workflow.')
                        audit('closed_work_order_edit_attempt', actor, {'wo_id': chosen_wo}, 'blocked')
                    elif st.button('Mark completed'):
                        updated = update_work_order(wos, chosen_wo, {'status': 'Completed', 'completed_at': datetime.now().isoformat(timespec='minutes')})
                        persist_work_orders(updated); audit('complete_work_order', actor, {'wo_id': chosen_wo}); st.success('Updated work order. Refresh to see the change.')
        elif tab_name == 'PM Schedule':
            st.subheader('Risk-based preventive schedule')
            pview = pm[pm.asset_id.isin(scoped_ids)]
            st.dataframe(pview, use_container_width=True, hide_index=True)
            if not pview.empty:
                fig = px.timeline(pview.head(100), x_start='recommended_date', x_end='recommended_date', y='asset_id', color='criticality', hover_data=['reason','assigned_tech_id'], title='Upcoming work (first 100 assets)')
                st.plotly_chart(fig, use_container_width=True)
        elif tab_name == 'Sensor Monitoring':
            st.subheader('IoT sensor history and live simulator')
            if scoped_assets.empty: st.info('No assets are visible.')
            else:
                aid = st.selectbox('Sensor asset', scoped_assets.asset_id.tolist(), key='sensor_asset')
                hist = sensors[sensors.asset_id == aid].sort_values('timestamp')
                if not hist.empty:
                    st.plotly_chart(px.line(hist, x='timestamp', y=['temperature_c','vibration_mm_s','pressure_bar','current_a'], title=f'{aid} sensor readings'), use_container_width=True)
                    flags = pd.read_csv(OUTPUT / 'sensor_anomalies.csv') if (OUTPUT / 'sensor_anomalies.csv').exists() else pd.DataFrame()
                    if not flags.empty:
                        recent = flags[flags.asset_id == aid].tail(30)
                        st.dataframe(recent[recent.anomaly_flag.astype(str).str.lower() == 'true'], use_container_width=True, hide_index=True)
                if st.button('Stream one new reading', key='stream_sensor'):
                    last = hist.iloc[-1] if len(hist) else pd.Series({'temperature_c':25,'vibration_mm_s':.6,'pressure_bar':3.2,'current_a':10})
                    rng = np.random.default_rng()
                    reading = {'timestamp': datetime.now().isoformat(timespec='seconds'), 'asset_id': aid,
                               'temperature_c': round(float(last.temperature_c) + float(rng.normal(0, 1.2)), 2),
                               'vibration_mm_s': round(max(.01, float(last.vibration_mm_s) + float(rng.normal(0, .25))), 3),
                               'pressure_bar': round(max(.01, float(last.pressure_bar) + float(rng.normal(0, .15))), 3),
                               'current_a': round(max(.01, float(last.current_a) + float(rng.normal(0, .65))), 2), 'run_hours': 8.0, 'synthetic_anomaly': False}
                    if rng.random() < .2: reading['vibration_mm_s'] = round(reading['vibration_mm_s'] + 3.2, 3)
                    sensor_all = pd.concat([sensors, pd.DataFrame([reading])], ignore_index=True)
                    sensor_all.to_csv(DATA / 'sensor_data.csv', index=False)
                    model_path = ROOT / 'models' / 'failure_classifier.pkl'
                    probability, rul_days = .1, 90
                    try:
                        import joblib
                        saved = joblib.load(model_path); pred_row = predictions[predictions.asset_id == aid].tail(1).copy()
                        if len(pred_row):
                            for name, col in [('temperature_mean_30d','temperature_c'),('vibration_mean_30d','vibration_mm_s'),('pressure_mean_30d','pressure_bar'),('current_mean_30d','current_a')]: pred_row[name] = reading[col]
                            probability = float(saved['model'].predict_proba(pred_row[saved['features']])[:,1][0])
                            rmodel = joblib.load(ROOT / 'models' / 'rul_predictor.pkl'); rul_days = float(np.clip(rmodel['model'].predict(pred_row[rmodel['features']])[0],1,365))
                    except Exception as e:
                        st.info(f'Model update unavailable: {type(e).__name__}; showing safe baseline estimate.')
                    zflag = abs(reading['vibration_mm_s'] - float(hist.vibration_mm_s.median())) / max(.01, float(hist.vibration_mm_s.std())) >= 3
                    alert = zflag or reading['temperature_c'] > 70
                    audit('sensor_simulation', actor, {'reading': reading, 'anomaly': alert, 'failure_probability': probability, 'rul_days': rul_days})
                    st.success(f"Reading streamed. {'Anomaly alert raised.' if alert else 'No anomaly threshold crossed.'} Failure probability: {probability:.0%}; estimated RUL: {rul_days:.0f} days.")
                    if alert:
                        a = scoped_assets.loc[scoped_assets.asset_id == aid].iloc[0]
                        st.markdown(draft_work_order(a, 'simulated sensor anomaly detected', probability, rul_days, str(reading), resolve_parts(a.type, parts)))
        elif tab_name == 'Failure Prediction':
            st.subheader('Failure risk over the next 30 days')
            if scoped_pred.empty: st.warning('Train models with scripts/bootstrap.py to show predictions.')
            else:
                st.dataframe(scoped_pred.sort_values('failure_probability', ascending=False).head(100), use_container_width=True, hide_index=True)
                st.plotly_chart(px.histogram(scoped_pred, x='failure_probability', nbins=30, title='Predicted risk distribution'), use_container_width=True)
                imp = pd.read_csv(OUTPUT / 'feature_importance.csv') if (OUTPUT / 'feature_importance.csv').exists() else pd.DataFrame()
                if not imp.empty: st.plotly_chart(px.bar(imp.head(10), x='importance', y='feature', orientation='h', title='Global model drivers'), use_container_width=True)
                audit('prediction_view', actor, {'records': len(scoped_pred), 'top_assets': scoped_pred.nlargest(10, 'failure_probability').asset_id.tolist()})
        elif tab_name == 'RUL':
            st.subheader('Remaining useful life forecast')
            if scoped_pred.empty: st.warning('No trained RUL model output is available.')
            else:
                rul_view = scoped_pred.merge(scoped_assets[['asset_id','criticality','type']], on='asset_id', how='left').sort_values('predicted_rul_days')
                st.dataframe(rul_view.head(100), use_container_width=True, hide_index=True)
                chosen = st.selectbox('Degradation curve asset', rul_view.asset_id.head(100).tolist())
                r = float(rul_view.loc[rul_view.asset_id == chosen, 'predicted_rul_days'].iloc[0])
                curve = pd.DataFrame({'days from now': np.arange(0, 181, 15), 'health index': np.clip(100 - np.arange(0,181,15) * (100 / max(30, r)), 0, 100)})
                st.plotly_chart(px.line(curve, x='days from now', y='health index', range_y=[0,100], title=f'{chosen} illustrative degradation curve'), use_container_width=True)
        elif tab_name == 'Technicians':
            tview = techs[techs.facility_id.isin(scoped_facilities.facility_id)].copy()
            counts = dispatch.groupby('assigned_tech_id').size()
            tview['assigned_open_wos'] = tview.tech_id.map(counts).fillna(0).astype(int)
            st.dataframe(tview.sort_values('assigned_open_wos'), use_container_width=True, hide_index=True)
            st.dataframe(dispatch[dispatch.asset_id.isin(scoped_ids)].head(100), use_container_width=True, hide_index=True)
        elif tab_name == 'Spare Parts':
            st.subheader('Min/max policy and stockout exposure')
            st.dataframe(parts_policy, use_container_width=True, hide_index=True)
            st.plotly_chart(px.scatter(parts_policy, x='lead_time_days', y='stockout_risk', size='critical_asset_share', color='status', hover_name='part_id'), use_container_width=True)
        elif tab_name == 'Vendors':
            st.subheader('Vendor service scorecards')
            st.dataframe(vendor_scores, use_container_width=True, hide_index=True)
            st.caption('Response time and first-time-fix figures are seeded demonstration estimates because the supplied work-order schema contains no vendor response timestamp fields.')
        elif tab_name == 'Compliance':
            st.subheader('Inspection register and expiry alerts')
            st.metric('Current items', f"{(scoped_comp.status == 'Current').sum()} / {len(scoped_comp)}")
            st.dataframe(scoped_comp.sort_values('days_to_due'), use_container_width=True, hide_index=True)
            st.plotly_chart(px.histogram(scoped_comp, x='alert_priority', color='type', title='Compliance items by alert priority'), use_container_width=True)
        elif tab_name == 'Analytics':
            st.subheader('Reliability and cost analysis')
            st.metric('Preventive work order share', f"{(wos.type == 'Preventive').mean():.1%}", help='Portfolio-wide share in the sample dataset; target is at least 70%.')
            st.dataframe(scoped_rel.sort_values('bad_actor_score', ascending=False).head(100), use_container_width=True, hide_index=True)
            trend_path = OUTPUT / 'reliability_trend.csv'
            if trend_path.exists():
                trend = pd.read_csv(trend_path)
                st.plotly_chart(px.line(trend, x='month', y='downtime_hours', color='type', title='Monthly downtime by work type'), use_container_width=True)
        elif tab_name == 'Reports':
            st.subheader('Reports and GenAI drafts')
            st.json({key: metrics.get(key) for key in ['failure_classifier','rul_regressor','anomaly_detector','quality_assessment','operational_impact_targets'] if key in metrics})
            report_path = ROOT / 'reports' / 'monthly_facility_report.md'
            if st.button('Generate / refresh monthly report'):
                st.session_state['facility_monthly_report'] = monthly_report(tables, rel, compliance)
                report_path.write_text(st.session_state['facility_monthly_report'], encoding='utf-8')
            report_text = st.session_state.get('facility_monthly_report', report_path.read_text(encoding='utf-8') if report_path.exists() else 'No report generated yet.')
            st.markdown(report_text)
            st.download_button('Download monthly briefing', report_text, 'monthly_facility_report.md', 'text/markdown')
            if st.button('Generate 5-Why sample'):
                result = five_why('AST0001', 'Repeated high-vibration alarm and a bearing seizure.', 'Vibration rose 65% over one week.')
                st.json(result)
                (OUTPUT / 'root_cause_ui_sample.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
            recs = capital_recommendations(assets, rel)
            if not recs.empty:
                st.write('Replacement screening candidates'); st.dataframe(recs.head(20), use_container_width=True, hide_index=True)
            st.download_button('Download report PDF', data=(ROOT / 'reports' / 'monthly_facility_report.pdf').read_bytes() if (ROOT / 'reports' / 'monthly_facility_report.pdf').exists() else b'', file_name='monthly_facility_report.pdf', mime='application/pdf')
            logs = LOGS / 'genai_log.csv'
            if logs.exists(): st.caption(f'GenAI output log contains {len(pd.read_csv(logs))} entries. See logs/genai_log.csv.')
        elif tab_name == 'Admin':
            st.subheader('Configuration and What-If simulator')
            st.write('Asset taxonomy: HVAC, Elevator, Generator, Plumbing, Electrical, Security, IT, Kitchen')
            st.write('SLA policy: P1 4 hours • P2 8 hours • P3 48 hours • P4 120 hours')
            st.write('Work order lifecycle: Open → Assigned → InProgress → OnHold / Completed → Closed. Closed items are immutable in this demo.')
            st.write('Roles:', ', '.join(ROLE_SCOPES))
            frequency = st.slider('PM frequency change (%)', -50, 100, 0)
            technician_delta = st.slider('Technician count change', -20, 20, 0)
            budget = st.slider('Budget change (%)', -50, 50, 0)
            defer = st.slider('Defer PM (%)', 0, 60, 0)
            baseline_cost = float(wos.cost.sum())
            baseline_down = float(wos.downtime_hours.sum())
            scenario = what_if(baseline_cost, baseline_down, frequency, technician_delta, budget, defer, len(techs))
            st.json(scenario)
            if st.button('Log scenario'):
                audit('what_if_scenario', actor, scenario); st.success('Scenario recorded in audit log.')
            st.caption('Model evaluation uses generated labels. Operational savings targets are planning targets and are not measured results.')
            with st.expander('Register a new asset'):
                with st.form('register_asset'):
                    new_name = st.text_input('Asset name')
                    new_type = st.selectbox('Asset type', ['HVAC','Elevator','Generator','Plumbing','Electrical','Security','IT','Kitchen'], key='new_asset_type')
                    new_facility = st.selectbox('Facility', facilities.facility_id.tolist(), key='new_asset_facility')
                    new_criticality = st.selectbox('Criticality', ['Low','Medium','High','Critical'], key='new_asset_criticality')
                    new_install = st.date_input('Install date', value=datetime.now().date())
                    new_cost = st.number_input('Replacement value', min_value=0.0, value=10000.0, step=500.0)
                    new_life = st.number_input('Expected life (years)', min_value=1, max_value=60, value=15)
                    new_status = st.selectbox('Status', ['Active','UnderMaintenance','Retired'], key='new_asset_status')
                    register = st.form_submit_button('Register and score')
                if register and new_name.strip():
                    max_asset_num = int(pd.to_numeric(assets.asset_id.str.extract(r'(\d+)$')[0], errors='coerce').max())
                    new_id = f'AST{max_asset_num + 1:04d}'
                    new_row = {'asset_id': new_id, 'name': new_name.strip(), 'type': new_type, 'facility_id': new_facility,
                               'location': 'Building-01/Floor-01/Room-01', 'criticality': new_criticality,
                               'install_date': new_install.isoformat(), 'cost': new_cost,
                               'warranty_end': new_install.isoformat(), 'expected_life_years': new_life,
                               'current_status': new_status, 'chronic_failure': False}
                    updated_assets = pd.concat([assets, pd.DataFrame([new_row])], ignore_index=True)
                    updated_assets.to_csv(DATA / 'assets.csv', index=False)
                    try:
                        from sqlalchemy import create_engine
                        engine = create_engine(f'sqlite:///{(DATA / "cmms.db").as_posix()}')
                        updated_assets.to_sql('assets', engine, if_exists='replace', index=False); engine.dispose()
                    except Exception:
                        pass
                    safe = predict_asset(new_row, None)
                    audit('register_asset', actor, {'asset': new_row, 'prediction': safe})
                    st.success(f"Registered {new_id}. No-sensor baseline: failure estimate {safe['failure_probability']:.0%}, RUL {safe['predicted_rul_days']:.0f} days.")
                elif register:
                    st.error('Enter an asset name before registering.')
