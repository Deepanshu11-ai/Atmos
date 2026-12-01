const formatKg = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format;
const formatMonth = new Intl.DateTimeFormat(undefined, { month: 'short', year: 'numeric', timeZone: 'UTC' }).format;
const formatTick = new Intl.DateTimeFormat(undefined, { month: 'short', timeZone: 'UTC' }).format;
const monthLabel = (period) => formatMonth(new Date(`${period}-01T00:00:00Z`));

function chart(history, forecast) {
  const observed = history.slice(-6).map((row) => ({ ...row, projected: false }));
  const rows = [...observed, ...forecast.map((row) => ({ ...row, projected: true }))];
  const maximum = Math.max(1, ...rows.map((row) => row.co2e_kg));
  const group = (points, label) => points.length ? `<div class="forecast-chart-group">
    <span class="forecast-group-label">${label}</span>
    ${points.map((row, i) => `<div class="forecast-column${row.projected ? ' projected' : ''}${row.projected && i === 0 ? ' boundary' : ''}">
      <div class="forecast-bar-zone"><span class="forecast-bar" style="--bar-height:${row.co2e_kg / maximum * 100}%" title="${monthLabel(row.period)}: ${formatKg(row.co2e_kg)} kg CO₂e"></span></div>
      <span class="forecast-month">${formatTick(new Date(`${row.period}-01T00:00:00Z`))}</span>
    </div>`).join('')}</div>` : '';
  return `<figure class="forecast-chart" aria-labelledby="forecast-chart-title">
    <figcaption><h2 id="forecast-chart-title">Monthly emissions</h2><span>kg CO₂e</span></figcaption>
    <div class="forecast-legend"><span><i></i> Recorded from bills</span>${forecast.length ? '<span><i></i> Projected</span>' : ''}</div>
    <div class="forecast-chart-grid" style="--forecast-columns:${rows.length}" aria-hidden="true">${group(observed, 'Recorded from bills')}${group(rows.slice(observed.length), 'Projected')}</div>
    <details class="forecast-values"><summary>View chart values</summary><table><thead><tr><th scope="col">Month</th><th scope="col">Source</th><th scope="col">kg CO₂e</th></tr></thead><tbody>${rows.map((row) => `<tr><th scope="row">${monthLabel(row.period)}</th><td>${row.projected ? 'Projected' : 'Recorded'}</td><td>${formatKg(row.co2e_kg)}</td></tr>`).join('')}</tbody></table></details>
  </figure>`;
}

export function forecastPage({ data, error, horizon, loading, noDepartment, admin, department, esc }) {
  const history = data?.history || [];
  const forecast = data?.forecast || [];
  const total = forecast.reduce((sum, point) => sum + point.co2e_kg, 0);
  const retry = '<button class="subtle-button" data-action="forecast-retry">Try again</button>';
  let notice = '';
  if (noDepartment) notice = '<h2>Choose a department first</h2><p>A forecast uses the analyzed bills for one department.</p><button class="pill-button dark" data-route="departments">Manage departments</button>';
  else if (loading) notice = '<h2>Loading forecast…</h2><p>Checking your department’s completed billing months.</p>';
  else if (error) notice = `<h2>Couldn’t load the forecast</h2><p>${esc(error)}</p>${retry}`;
  else if (data?.status === 'insufficient_history') notice = `<h2>${history.length} of ${data.min_months} consecutive months available</h2><p>Add and analyze bills for at least ${data.min_months} consecutive, closed months. Missing months aren’t treated as zero.</p><button class="pill-button dark" data-route="${admin ? 'bills' : 'emissions'}">${admin ? 'Open Bills' : 'Open Emissions'}</button>`;
  else if (data?.status === 'not_configured') notice = '<h2>The forecast service isn’t connected</h2><p>Your bill history is available. Ask your Atmos operator to connect the forecasting service.</p>';
  else if (data?.status === 'unavailable') notice = `<h2>The forecast service didn’t respond</h2><p>Your bill history is still available. Try again, or ask your Atmos operator to check the model.</p>${retry}`;
  return `<section class="forecast-page" aria-labelledby="forecast-heading">
    <header class="forecast-heading"><div><h1 id="forecast-heading">Emissions forecast</h1><p>See projected emissions from ${department ? `<strong>${esc(department)}</strong>’s` : 'your department’s'} analyzed bills.</p></div>
    <label class="forecast-horizon">Forecast window <select id="forecast-horizon" ${noDepartment ? 'disabled' : ''}>${[1, 3, 6].map((n) => `<option value="${n}"${n === horizon ? ' selected' : ''}>${n} ${n === 1 ? 'month' : 'months'}</option>`).join('')}</select></label></header>
    ${notice ? `<div class="forecast-notice" role="${loading ? 'status' : 'region'}" aria-label="Forecast status">${notice}</div>` : ''}
    ${forecast.length && data.trained_on === 'synthetic_demo' ? '<p class="forecast-demo"><strong>Demo model:</strong> Trained on synthetic data. Not for reporting or planning.</p>' : ''}
    ${forecast.length ? `<div class="forecast-summary"><div><span>Projected over ${forecast.length} ${forecast.length === 1 ? 'month' : 'months'}</span><strong>${formatKg(total)} <small>kg CO₂e</small></strong></div><p>From ${monthLabel(forecast[0].period)} through ${monthLabel(forecast.at(-1).period)}.<br>Based on bills through ${monthLabel(data.history_through)}.</p></div>` : ''}
    ${data?.stale && forecast.length ? '<p class="forecast-warning">Some projections start in past months because more recent completed bills are missing. Add newer bills for an up-to-date outlook.</p>' : ''}
    ${history.length ? chart(history, forecast) : ''}
    ${forecast.length ? `<footer class="forecast-footnote"><p>Estimates cover activities represented in your bills, not your entire carbon footprint.</p><span>Model ${esc(data.model)} · v${esc(data.model_version)}</span></footer>` : ''}
  </section>`;
}
