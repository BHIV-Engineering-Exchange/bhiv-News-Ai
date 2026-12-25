/**
 * Samachar + Guptachar TANTRA Execution Participant Adapter
 *
 * Implements TANTRA's EXECUTION_PARTICIPANT interface:
 *   executeWorkload(workload, trace_id, execution_id, context)
 *
 * Coexistence design:
 *   - Routes `cap-samachar-*` and `cap-guptachar-*` workloads to Samachar
 *     (${SAMACHAR_BASE_URL}/api/v1/tantra/execute).
 *   - Delegates all other workloads (e.g. `cap-mangrove-monitoring`, plain
 *     string workloads, MASTERDB capabilities) to TANTRA's default
 *     `execution_participant.js` so existing participants remain operational.
 */

const crypto = require('crypto');
const path = require('path');

const SAMACHAR_BASE_URL = (process.env.SAMACHAR_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const SAMACHAR_TIMEOUT_MS = parseInt(process.env.SAMACHAR_TIMEOUT_MS || '20000', 10);

function extractCapabilityId(workload) {
  if (typeof workload === 'string') {
    return workload;
  }
  if (workload && typeof workload === 'object' && typeof workload.capability_id === 'string') {
    return workload.capability_id;
  }
  return null;
}

function isSamacharCapability(workload) {
  const capId = extractCapabilityId(workload);
  return typeof capId === 'string' && (capId.startsWith('cap-samachar-') || capId.startsWith('cap-guptachar-'));
}

function loadDefaultParticipant() {
  const candidates = [];
  if (process.env.TANTRA_DEFAULT_PARTICIPANT) {
    candidates.push(path.resolve(process.env.TANTRA_DEFAULT_PARTICIPANT));
  }
  if (require.main && require.main.filename) {
    candidates.push(path.join(path.dirname(require.main.filename), 'execution_participant.js'));
  }
  candidates.push(path.join(process.cwd(), 'execution_participant.js'));

  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch {
      // try next candidate
    }
  }
  throw new Error('Default TANTRA execution_participant.js not found for non-Samachar workload delegation');
}

async function executeWorkload(workload, trace_id, execution_id, context = {}) {
  if (!trace_id || !execution_id) {
    throw new Error('trace_id and execution_id are required by TANTRA Execution contract');
  }

  if (!isSamacharCapability(workload)) {
    const defaultParticipant = loadDefaultParticipant();
    return await defaultParticipant.executeWorkload(workload, trace_id, execution_id, context);
  }

  const token = context.token;
  if (!token) {
    throw new Error('Sarathi bridge_signature token is required in execution context');
  }

  const cet_hash =
    (context.bridgeTokenData && context.bridgeTokenData.cet_hash) ||
    crypto.createHash('sha256').update(`${trace_id}:${execution_id}`).digest('hex');

  const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${token}`,
    'X-Sarathi-Trace-Id': trace_id,
    'X-Sarathi-Execution-Id': execution_id,
    'X-Sarathi-Cet-Hash': cet_hash,
  };

  if (workload && typeof workload === 'object' && workload.guptachar_authorization) {
    headers['X-Guptachar-Authorization'] = workload.guptachar_authorization;
  }

  const sanitizedWorkload =
    workload && typeof workload === 'object'
      ? { ...workload }
      : workload;
  if (sanitizedWorkload && typeof sanitizedWorkload === 'object') {
    delete sanitizedWorkload.guptachar_authorization;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), SAMACHAR_TIMEOUT_MS);

  try {
    const response = await fetch(`${SAMACHAR_BASE_URL}/api/v1/tantra/execute`, {
      method: 'POST',
      headers,
      signal: controller.signal,
      body: JSON.stringify({
        workload: sanitizedWorkload,
        trace_id,
        execution_id,
        cet_hash,
        bridge_signature: `Bearer ${token}`,
      }),
    });

    const text = await response.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { raw: text };
    }

    if (!response.ok) {
      const err = new Error(`Samachar participant rejected [${response.status}]: ${data.detail || response.statusText}`);
      err.response = { status: response.status, data };
      throw err;
    }

    return data;
  } finally {
    clearTimeout(timer);
  }
}

module.exports = {
  executeWorkload,
  isSamacharCapability,
  extractCapabilityId,
};
