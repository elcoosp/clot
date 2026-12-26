// Blood Bank web client. BloodX (WebAssembly) renders the shell and owns the active tab; this
// script loads data from the JSON API after every render, fills the page containers and submits
// the forms. BloodX messages carry no payload and WASI has no sockets, so fetch and form values
// live here.
(() => {
  'use strict';

  const GROUPS = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];
  const DEFAULT_API = 'http://127.0.0.1:8080';

  // Only an absolute http(s) API base is accepted; anything else (javascript:, data:, file:,
  // blob:, credentials in the URL) falls back to the built-in default.
  function resolveApi(raw) {
    const candidate = String(raw || '').trim();
    if (!candidate) return { base: DEFAULT_API, rejected: false };
    let url;
    try {
      url = new URL(candidate, location.href);
    } catch {
      return { base: DEFAULT_API, rejected: true };
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') {
      return { base: DEFAULT_API, rejected: true };
    }
    if (url.username || url.password) {
      return { base: DEFAULT_API, rejected: true };
    }
    url.search = '';
    url.hash = '';
    return { base: url.toString().replace(/\/+$/, ''), rejected: false };
  }

  const query = new URLSearchParams(location.search);
  const resolved = resolveApi(query.get('api') || window.BLOODBANK_API || DEFAULT_API);
  const API = resolved.base;

  let toastTimer = 0;

  function notify(message, kind = 'info') {
    const el = document.querySelector('[data-field="toast"]');
    if (!el) return;
    el.textContent = message;
    el.dataset.kind = kind;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      if (el.textContent === message) el.textContent = '';
    }, 5000);
  }

  function setField(name, value) {
    const el = document.querySelector(`[data-field="${name}"]`);
    if (el) el.textContent = value;
  }

  async function request(path, options = {}) {
    const headers = { Accept: 'application/json', ...(options.headers || {}) };
    if (options.body !== undefined) headers['Content-Type'] = 'application/json';
    let response;
    try {
      response = await fetch(API + path, { ...options, headers });
    } catch (cause) {
      throw new Error(`cannot reach ${API} (${cause.message || cause})`);
    }
    const text = await response.text();
    let body = null;
    if (text) {
      try {
        body = JSON.parse(text);
      } catch {
        body = text;
      }
    }
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      if (body && typeof body === 'object') {
        message = text_of(body.error ?? body.message ?? body.detail ?? message);
      } else if (typeof body === 'string' && body.trim()) {
        message = body.trim();
      }
      throw new Error(message);
    }
    return body;
  }

  function text_of(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'object') {
      const inner = value.message ?? value.error ?? value.detail;
      return inner ? text_of(inner) : JSON.stringify(value);
    }
    return String(value);
  }

  // Accepts a bare array or the common envelopes, so either backend can answer.
  function listOf(body, key) {
    if (Array.isArray(body)) return body;
    if (body && typeof body === 'object') {
      for (const candidate of [key, 'items', 'data', 'results']) {
        if (Array.isArray(body[candidate])) return body[candidate];
      }
    }
    return [];
  }

  function formatTime(value) {
    if (value === null || value === undefined || value === '') return '—';
    let ms = typeof value === 'number' ? value : Number(value);
    if (!Number.isFinite(ms)) ms = Date.parse(value);
    if (!Number.isFinite(ms)) return String(value);
    if (ms > 0 && ms < 100000000000) ms *= 1000;
    const date = new Date(ms);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
  }

  function toMs(value) {
    if (!value) return null;
    const ms = new Date(value).getTime();
    return Number.isFinite(ms) ? ms : null;
  }

  function toLocalInput(date) {
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  }

  function fillRows(id, rows, headers, emptyText) {
    const tbody = document.getElementById(id);
    if (!tbody) return;
    tbody.replaceChildren();
    if (!rows.length) {
      showProblem(id, headers.length, emptyText || 'Nothing yet', false);
      return;
    }
    const fragment = document.createDocumentFragment();
    for (const values of rows) {
      const tr = document.createElement('tr');
      for (const value of values) {
        const td = document.createElement('td');
        td.textContent = value === null || value === undefined || value === '' ? '—' : String(value);
        tr.append(td);
      }
      fragment.append(tr);
    }
    tbody.append(fragment);
  }

  function showProblem(id, colspan, message, isError = true) {
    const tbody = document.getElementById(id);
    if (!tbody) return;
    tbody.replaceChildren();
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.className = isError ? 'empty error' : 'empty';
    td.colSpan = colspan;
    td.textContent = message;
    tr.append(td);
    tbody.append(tr);
  }

  function fillSelect(id, items, valueOf, labelOf, placeholder) {
    const select = document.getElementById(id);
    if (!select) return;
    const previous = select.value;
    const options = [{ value: '', label: placeholder }];
    for (const item of items) options.push({ value: String(valueOf(item)), label: labelOf(item) });
    select.replaceChildren(
      ...options.map((option) => {
        const el = document.createElement('option');
        el.value = option.value;
        el.textContent = option.label;
        return el;
      }),
    );
    if (previous && options.some((option) => option.value === previous)) select.value = previous;
  }

  function selectMessage(id, message) {
    const select = document.getElementById(id);
    if (!select) return;
    const option = document.createElement('option');
    option.value = '';
    option.textContent = message;
    select.replaceChildren(option);
  }

  function normalizeStock(body) {
    const rows = listOf(body, 'stock');
    const byGroup = new Map();
    for (const row of rows) {
      if (!row || typeof row !== 'object') continue;
      const group = row.blood_group ?? row.group ?? row.bloodGroup;
      if (!group) continue;
      byGroup.set(String(group), {
        units: Number(row.units ?? row.count ?? 0),
        volume_ml: Number(row.volume_ml ?? row.volume ?? 0),
      });
    }
    if (!rows.length && body && typeof body === 'object') {
      for (const group of GROUPS) {
        const value = body[group];
        if (value === undefined || value === null) continue;
        if (typeof value === 'object') {
          byGroup.set(group, {
            units: Number(value.units ?? value.count ?? 0),
            volume_ml: Number(value.volume_ml ?? value.volume ?? 0),
          });
        } else {
          byGroup.set(group, { units: Number(value) || 0, volume_ml: 0 });
        }
      }
    }
    return GROUPS.map((group) => ({ blood_group: group, ...(byGroup.get(group) || { units: 0, volume_ml: 0 }) }));
  }

  const unitLabel = (unit) => `${unit.code} — ${unit.blood_group} ${unit.component} (${unit.volume_ml} ml)`;
  const patientLabel = (patient) => `#${patient.id} ${patient.name} (${patient.blood_group})`;

  async function loadDashboard() {
    const [donorsResult, stockResult, expiringResult] = await Promise.allSettled([
      request('/donors'),
      request('/stock'),
      request('/expiring?days=7'),
    ]);

    if (donorsResult.status === 'fulfilled') {
      setField('count-donors', String(listOf(donorsResult.value, 'donors').length));
    } else {
      setField('count-donors', '—');
    }

    if (stockResult.status === 'fulfilled') {
      const stock = normalizeStock(stockResult.value);
      fillRows(
        'stock-body',
        stock.map((row) => [row.blood_group, row.units, row.volume_ml]),
        ['Blood group', 'Units available', 'Volume (ml)'],
        'No stock reported',
      );
      setField('count-units', String(stock.reduce((total, row) => total + row.units, 0)));
    } else {
      setField('count-units', '—');
      showProblem('stock-body', 3, `Stock unavailable: ${stockResult.reason.message}`);
    }

    if (expiringResult.status === 'fulfilled') {
      const units = listOf(expiringResult.value, 'units');
      fillRows(
        'expiring-body',
        units.map((unit) => [unit.code, unit.blood_group, unit.component, formatTime(unit.expires_at)]),
        ['Code', 'Group', 'Component', 'Expires'],
        'Nothing expires in the next 7 days',
      );
      setField('count-expiring', String(units.length));
    } else {
      setField('count-expiring', '—');
      showProblem('expiring-body', 4, `Expiring units unavailable: ${expiringResult.reason.message}`);
    }
  }

  async function loadDonors() {
    try {
      const donors = listOf(await request('/donors'), 'donors');
      fillRows(
        'donors-body',
        donors.map((donor) => [
          donor.id,
          donor.name,
          donor.email,
          donor.blood_group,
          donor.phone ?? '',
          formatTime(donor.last_donation_at),
        ]),
        ['ID', 'Name', 'Email', 'Group', 'Phone', 'Last donation'],
        'No donors yet — add the first one above',
      );
    } catch (error) {
      showProblem('donors-body', 6, `Could not load donors: ${error.message}`);
    }
  }

  async function loadUnits() {
    const form = document.getElementById('unit-form');
    if (form) {
      const collected = form.elements.collected_at;
      const expires = form.elements.expires_at;
      const now = new Date();
      if (collected && !collected.value) collected.value = toLocalInput(now);
      if (expires && !expires.value) expires.value = toLocalInput(new Date(now.getTime() + 35 * 86400000));
    }

    const [unitsResult, donorsResult] = await Promise.allSettled([request('/units'), request('/donors')]);

    if (donorsResult.status === 'fulfilled') {
      fillSelect(
        'unit-donor',
        listOf(donorsResult.value, 'donors'),
        (donor) => donor.id,
        (donor) => `#${donor.id} ${donor.name} (${donor.blood_group})`,
        'Select a donor…',
      );
    } else {
      selectMessage('unit-donor', `Donors unavailable: ${donorsResult.reason.message}`);
    }

    if (unitsResult.status === 'fulfilled') {
      const units = listOf(unitsResult.value, 'units');
      fillRows(
        'units-body',
        units.map((unit) => [
          unit.code,
          unit.blood_group,
          unit.component,
          unit.volume_ml,
          unit.donor_id,
          formatTime(unit.collected_at),
          formatTime(unit.expires_at),
          unit.status,
        ]),
        ['Code', 'Group', 'Component', 'Volume (ml)', 'Donor', 'Collected', 'Expires', 'Status'],
        'No units in inventory — add the first one above',
      );
    } else {
      showProblem('units-body', 8, `Could not load units: ${unitsResult.reason.message}`);
    }
  }

  async function loadTransfuse() {
    const [unitsResult, patientsResult] = await Promise.allSettled([request('/units'), request('/patients')]);

    if (unitsResult.status === 'fulfilled') {
      const available = listOf(unitsResult.value, 'units').filter((unit) => !unit.status || unit.status === 'available');
      fillSelect('transfusion-unit', available, (unit) => unit.id, unitLabel, 'Select an available unit…');
    } else {
      selectMessage('transfusion-unit', `Units unavailable: ${unitsResult.reason.message}`);
    }

    if (patientsResult.status === 'fulfilled') {
      fillSelect(
        'transfusion-patient',
        listOf(patientsResult.value, 'patients'),
        (patient) => patient.id,
        patientLabel,
        'Select a patient…',
      );
    } else {
      selectMessage('transfusion-patient', `Patients unavailable: ${patientsResult.reason.message}`);
    }
  }

  async function loadHistory() {
    try {
      const transfusions = listOf(await request('/transfusions'), 'transfusions');
      fillRows(
        'transfusions-body',
        transfusions.map((item) => [
          item.id,
          item.unit_id ?? item.unit?.code ?? '',
          item.patient_id ?? item.patient?.name ?? '',
          formatTime(item.transfused_at),
          item.notes ?? '',
        ]),
        ['ID', 'Unit', 'Patient', 'Transfused at', 'Notes'],
        'No transfusions recorded yet',
      );
    } catch (error) {
      showProblem('transfusions-body', 5, `Could not load transfusions: ${error.message}`);
    }
  }

  function loadPage(page) {
    if (page === 'dashboard') return loadDashboard();
    if (page === 'donors') return loadDonors();
    if (page === 'units') return loadUnits();
    if (page === 'transfuse') return loadTransfuse();
    if (page === 'history') return loadHistory();
    return Promise.resolve();
  }

  async function withBusy(form, work) {
    const button = form.querySelector('button[type="submit"]');
    if (button) button.disabled = true;
    try {
      await work();
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function submitDonor(form) {
    const data = new FormData(form);
    const payload = {
      name: String(data.get('name') || '').trim(),
      email: String(data.get('email') || '').trim(),
      blood_group: String(data.get('blood_group') || ''),
      phone: String(data.get('phone') || '').trim() || null,
    };
    if (!payload.name || !payload.email) return notify('Name and email are required', 'error');
    await withBusy(form, async () => {
      try {
        const created = await request('/donors', { method: 'POST', body: JSON.stringify(payload) });
        form.reset();
        notify(`Donor ${created && created.id ? `#${created.id}` : ''} created`, 'ok');
        await loadDonors();
      } catch (error) {
        notify(`Could not add donor: ${error.message}`, 'error');
      }
    });
  }

  async function submitPatient(form) {
    const data = new FormData(form);
    const payload = {
      name: String(data.get('name') || '').trim(),
      blood_group: String(data.get('blood_group') || ''),
      hospital: String(data.get('hospital') || '').trim() || null,
    };
    if (!payload.name) return notify('Patient name is required', 'error');
    await withBusy(form, async () => {
      try {
        const created = await request('/patients', { method: 'POST', body: JSON.stringify(payload) });
        form.reset();
        notify(`Patient ${created && created.id ? `#${created.id}` : ''} created`, 'ok');
        await loadTransfuse();
      } catch (error) {
        notify(`Could not add patient: ${error.message}`, 'error');
      }
    });
  }

  async function submitUnit(form) {
    const data = new FormData(form);
    const payload = {
      code: String(data.get('code') || '').trim(),
      donor_id: Number(data.get('donor_id')),
      blood_group: String(data.get('blood_group') || ''),
      component: String(data.get('component') || ''),
      volume_ml: Number(data.get('volume_ml')),
      collected_at: toMs(String(data.get('collected_at') || '')),
      expires_at: toMs(String(data.get('expires_at') || '')),
    };
    if (!payload.code) return notify('Unit code is required', 'error');
    if (!Number.isFinite(payload.donor_id) || payload.donor_id <= 0) return notify('Select a donor', 'error');
    if (!Number.isFinite(payload.volume_ml) || payload.volume_ml <= 0) return notify('Volume must be a positive number', 'error');
    if (payload.collected_at === null || payload.expires_at === null) return notify('Collected and expiry dates are required', 'error');
    await withBusy(form, async () => {
      try {
        const created = await request('/units', { method: 'POST', body: JSON.stringify(payload) });
        form.reset();
        notify(`Unit ${created && created.code ? created.code : payload.code} added`, 'ok');
        await loadUnits();
      } catch (error) {
        notify(`Could not add unit: ${error.message}`, 'error');
      }
    });
  }

  async function submitTransfusion(form) {
    const data = new FormData(form);
    const payload = {
      unit_id: Number(data.get('unit_id')),
      patient_id: Number(data.get('patient_id')),
      transfused_at: Date.now(),
      notes: String(data.get('notes') || '').trim() || null,
    };
    if (!Number.isFinite(payload.unit_id) || payload.unit_id <= 0) return notify('Select an available unit', 'error');
    if (!Number.isFinite(payload.patient_id) || payload.patient_id <= 0) return notify('Select a patient', 'error');
    await withBusy(form, async () => {
      try {
        const created = await request('/transfusions', { method: 'POST', body: JSON.stringify(payload) });
        form.reset();
        notify(`Transfusion ${created && created.id ? `#${created.id}` : ''} recorded`, 'ok');
        await loadTransfuse();
      } catch (error) {
        notify(`Transfusion refused: ${error.message}`, 'error');
      }
    });
  }

  const forms = {
    'donor-form': submitDonor,
    'patient-form': submitPatient,
    'unit-form': submitUnit,
    'transfusion-form': submitTransfusion,
  };

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !forms[form.id]) return;
    event.preventDefault();
    forms[form.id](form);
  });

  let announcedApiFallback = false;

  document.addEventListener('bloodx:render', () => {
    const apiEl = document.querySelector('[data-field="api-base"]');
    if (apiEl) apiEl.textContent = API;
    if (resolved.rejected && !announcedApiFallback) {
      announcedApiFallback = true;
      notify(`Ignored an unsafe API base; using ${API}`, 'error');
    }
    const section = document.querySelector('main section[data-page]');
    if (section) loadPage(section.dataset.page);
  });
})();
