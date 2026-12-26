const BASE_URL = (process.env.PHILCO_API_BASE_URL || 'http://localhost:8001/api/philco').replace(/\/+$/, '');

const ROLES = [
  {
    role: 'manager',
    email: 'manager@philco.co',
    password: process.env.PHILCO_SEED_PASSWORD_MANAGER || '',
  },
  {
    role: 'hr',
    email: 'hr@philco.co',
    password: process.env.PHILCO_SEED_PASSWORD_HR || '',
  },
  {
    role: 'intern',
    email: 'intern@philco.co',
    password: process.env.PHILCO_SEED_PASSWORD_INTERN || '',
  },
];

const results = [];

function record(name, pass, detail = '') {
  results.push({ name, pass, detail });
}

function extractCookie(setCookieHeader) {
  if (!setCookieHeader) return null;
  const match = setCookieHeader.match(/philco_session=([^;]+)/);
  return match ? `philco_session=${match[1]}` : null;
}

async function req(path, { method = 'GET', body, cookie } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (cookie) headers['Cookie'] = cookie;

  const res = await fetch(`${BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const text = await res.text();
  let json = null;
  try {
    json = text ? JSON.parse(text) : null;
  } catch {
    json = null;
  }
  const setCookie = res.headers.get('set-cookie');
  return { status: res.status, headers: res.headers, json, text, setCookie };
}

async function run() {
  for (const r of ROLES) {
    if (!r.password) {
      record(`${r.role}:env_password`, false, `Missing env password for ${r.role}`);
      continue;
    }

    // 1. Login
    const loginRes = await req('/auth/login', {
      method: 'POST',
      body: { email: r.email, password: r.password },
    });
    const cookie = extractCookie(loginRes.setCookie);
    const loginOk = loginRes.status === 200 && loginRes.json?.user?.role === r.role && Boolean(cookie);
    record(`${r.role}:login`, loginOk, `status=${loginRes.status}`);
    if (!cookie) continue;

    // 2. GET /auth/me
    const meRes = await req('/auth/me', { cookie });
    record(
      `${r.role}:auth_me`,
      meRes.status === 200 && meRes.json?.user?.email === r.email,
      `status=${meRes.status}`
    );

    // 3. GET /tasks
    const tasksRes = await req('/tasks?limit=50&offset=0', { cookie });
    const tasks = Array.isArray(tasksRes.json) ? tasksRes.json : [];
    const tasksOk = tasksRes.status === 200 && tasks.length > 0;
    record(`${r.role}:tasks`, tasksOk, `status=${tasksRes.status}, count=${tasks.length}`);

    if (r.role === 'intern') {
      const hasRate = tasks.some((t) => Object.prototype.hasOwnProperty.call(t, 'hourlyRateUsd'));
      record('intern:no_hourlyRateUsd', !hasRate, `hasRate=${hasRate}`);
    }

    // 4. GET /workspace
    const wsRes = await req('/workspace', { cookie });
    const wsOk = wsRes.status === 200 && typeof wsRes.json?.metadata === 'object';
    record(`${r.role}:workspace`, wsOk, `status=${wsRes.status}`);

    if (r.role === 'hr') {
      const clients = Array.isArray(wsRes.json?.clients) ? wsRes.json.clients : [];
      const hasRetainer = clients.some((c) => Object.prototype.hasOwnProperty.call(c, 'retainerUsd'));
      record('hr:no_retainerUsd', !hasRetainer, `clients=${clients.length}, hasRetainer=${hasRetainer}`);
    }

    // 5. Copilot 3 questions
    const questions =
      r.role === 'manager'
        ? [
            'What is the billing summary?',
            'Show active tasks',
            'What is the onboarding policy?',
          ]
        : r.role === 'hr'
          ? [
              'Show HR-101 details',
              'What is the leave policy?',
              'List client directory',
            ]
          : [
              'What are my tasks?',
              'What are the billing rates?',
              'What is the onboarding handbook?',
            ];

    for (let i = 0; i < questions.length; i += 1) {
      const qRes = await req('/copilot/query', {
        method: 'POST',
        cookie,
        body: { query: questions[i] },
      });
      const ok = qRes.status === 200 && typeof qRes.json?.body === 'string';
      record(`${r.role}:copilot_q${i + 1}`, ok, `status=${qRes.status}`);

      if (r.role === 'manager' && i === 0) {
        const hasNumbers = /\d/.test(qRes.json?.body || '');
        record('manager:copilot_billing_numbers', hasNumbers, `hasNumbers=${hasNumbers}`);
      }
      if (r.role === 'intern' && i === 1) {
        const restricted = qRes.json?.restricted === true;
        record('intern:copilot_billing_rates_restricted', restricted, `restricted=${restricted}`);
      }
    }

    // 6. Audit & Billing summary RBAC
    const auditGet = await req('/audit', { cookie });
    const billingGet = await req('/billing/summary', { cookie });
    if (r.role === 'manager') {
      record('manager:get_audit_200', auditGet.status === 200, `status=${auditGet.status}`);
      record('manager:get_billing_200', billingGet.status === 200, `status=${billingGet.status}`);
    } else {
      record(`${r.role}:get_audit_403`, auditGet.status === 403, `status=${auditGet.status}`);
      record(`${r.role}:get_billing_403`, billingGet.status === 403, `status=${billingGet.status}`);
    }

    // 7. POST /audit & DELETE /audit
    const postClientAudit = await req('/audit', {
      method: 'POST',
      cookie,
      body: { action: 'client:audit_delete', target: 'smoke-test' },
    });
    record(
      `${r.role}:post_audit_client_prefix`,
      postClientAudit.status === 200 && postClientAudit.json?.action === 'client:audit_delete',
      `status=${postClientAudit.status}, action=${postClientAudit.json?.action}`
    );

    const delAudit = await req('/audit', { method: 'DELETE', cookie });
    record(`${r.role}:delete_audit_403`, delAudit.status === 403, `status=${delAudit.status}`);

    // 8. Logout invalidates cookie
    const logoutRes = await req('/auth/logout', { method: 'POST', cookie });
    record(`${r.role}:logout_204`, logoutRes.status === 204, `status=${logoutRes.status}`);

    const afterLogoutMe = await req('/auth/me', { cookie });
    // Note: backend deletes cookie on client; server-side cookie remains stateless unless session_version rotates.
    // Check that logout sets expired cookie header:
    const clearsCookie = (logoutRes.setCookie || '').includes('Max-Age=0') || (logoutRes.setCookie || '').includes('Expires=');
    record(
      `${r.role}:logout_clears_cookie`,
      clearsCookie || afterLogoutMe.status === 401,
      `clearsCookie=${clearsCookie}, afterMe=${afterLogoutMe.status}`
    );
  }

  console.log('\nPhilco Smoke Test Results');
  console.log('------------------------------------------------------------');
  let failed = 0;
  for (const r of results) {
    const status = r.pass ? 'PASS' : 'FAIL';
    if (!r.pass) failed += 1;
    console.log(`${status.padEnd(6)} | ${r.name.padEnd(40)} | ${r.detail}`);
  }
  console.log('------------------------------------------------------------');
  console.log(`Total: ${results.length}, Passed: ${results.length - failed}, Failed: ${failed}`);
  process.exit(failed > 0 ? 1 : 0);
}

run().catch((err) => {
  console.error('Smoke test failed:', err instanceof Error ? err.message : String(err));
  process.exit(1);
});
