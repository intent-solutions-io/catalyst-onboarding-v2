'use strict';
// Gate used by the operator's two single-message clients immediately before SMTP.
// No provider login, message body, or address goes to the V2 command.
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const hash = value => crypto.createHash('sha256').update(value, 'utf8').digest('hex');
const digest = x => typeof x === 'string' && /^[a-f0-9]{64}$/.test(x);
function requireSafe(ok) {
  if (!ok) throw new Error('Message held. Review the V2 audience or use authorized individual support.');
}
function messageDigest(mail) {
  return hash(JSON.stringify([mail.from, mail.replyTo || '', mail.subject, mail.text || '', mail.html || '']));
}
function bodyKey(value) {
  return hash(value.normalize('NFKC').toLowerCase().replace(/\s+/gu, ' ').trim());
}
function bindIndividual(directory, key, target) {
  // Atomic across shells, including parallel single sends through either client.
  const entry = path.join(directory, key);
  try {
    fs.writeFileSync(entry, target, {mode: 0o600, flag: 'wx', flush: true});
  } catch (e) {
    if (e.code !== 'EEXIST') throw e;
    requireSafe(fs.lstatSync(entry).isFile() && fs.readFileSync(entry, 'utf8') === target);
  }
}
function redeem(host, request, policyFile, policyBytes) {
  requireSafe(/^[a-zA-Z0-9][a-zA-Z0-9.-]*$/.test(host));
  const started = process.hrtime.bigint();
  const result = spawnSync('/usr/bin/ssh', ['-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
    host, 'sudo -n /usr/local/sbin/catalyst-v2-manage catalyst_distribution --claim'], {
    input: JSON.stringify(request), encoding: 'utf8', timeout: 15000, maxBuffer: 8192,
  });
  requireSafe(result.status === 0);
  const answer = JSON.parse(result.stdout);
  // A local withdrawal during the remote claim must stop this handoff,
  // even when V2 already consumed the destination.
  requireSafe(fs.readFileSync(policyFile).equals(policyBytes));
  requireSafe(answer.permit === request.nonce && Number.isSafeInteger(answer.until) &&
    Number.isSafeInteger(answer.remaining_ms) && answer.remaining_ms <= 10000 &&
    Number(process.hrtime.bigint() - started) / 1e6 < answer.remaining_ms &&
    Date.now() < answer.until * 1000);
}
function checkTransport(mail) {
  // Never accept an alternate envelope, raw MIME, headers, or transport plugin
  // that could change the reviewed content or address after this check.
  const allowed = new Set(['from', 'to', 'subject', 'text', 'html', 'replyTo',
    'inReplyTo', 'references', 'attachments']);
  requireSafe(mail && Object.getPrototypeOf(mail) === Object.prototype);
  for (const key of Reflect.ownKeys(mail)) {
    const field = Object.getOwnPropertyDescriptor(mail, key);
    requireSafe(allowed.has(key) && Object.hasOwn(field, 'value'));
    if (key === 'attachments') {
      requireSafe(Array.isArray(field.value));
    } else {
      requireSafe(typeof field.value === 'string');
      if (!['text', 'html'].includes(key)) requireSafe(!/[\r\n]/u.test(field.value));
    }
  }
  requireSafe(['from', 'to', 'subject'].every(k => Object.hasOwn(mail, k) && mail[k].trim()));
}
function guard(mail, args) {
  checkTransport(mail);
  const policyFile = path.join(__dirname, 'policy.json');
  const policyBytes = fs.readFileSync(policyFile);
  const policy = JSON.parse(policyBytes.toString('utf8'));
  const directory = path.join(__dirname, 'individual');
  const stat = fs.lstatSync(directory);
  requireSafe(stat.isDirectory() && stat.uid === process.geteuid() && !(stat.mode & 0o077));
  requireSafe(args.to.length === 1 && !args.cc.length && !args.bcc.length && !mail.cc && !mail.bcc &&
    mail.to === args.to[0] && /^[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+$/.test(mail.to) &&
    !/[\r\n]/.test(mail.from + mail.subject + (mail.replyTo || '')));
  const destination = hash(mail.to.toLowerCase());
  const bodies = [mail.text, mail.html].filter(Boolean);
  requireSafe(bodies.length > 0);
  // Separate original-incident hold. Even an approved future campaign cannot lift it.
  requireSafe(!policy.hold.includes(bodyKey(mail.subject)) &&
    bodies.every(body => !policy.hold.includes(bodyKey(body)) && !(body.match(/https?:\/\/[^\s"<>()?]+/gu) || [])
      .some(link => policy.links.includes(hash(link)))));
  if (args.distribution !== undefined) {
    requireSafe(policy.commissioned === true && digest(args.distribution) &&
      !args.individual && !mail.inReplyTo && !mail.references && !args.threadHeadersFile &&
      !mail.attachments?.length);
    return redeem(policy.host, {plan: args.distribution, message: messageDigest(mail), destination,
      nonce: crypto.randomBytes(32).toString('hex')}, policyFile, policyBytes);
  }
  // Existing scheduled support to one pinned operator can continue unchanged.
  requireSafe(args.individual === true || Boolean(mail.inReplyTo) || policy.operator.includes(destination));
  for (const content of bodies) {
    requireSafe(content.trim().length > 0);
    bindIndividual(directory, bodyKey(content), destination);
  }
}
module.exports = {guard, messageDigest, bodyKey};
