'use strict';
// Synthetic transport harness. No SMTP, mailbox, gateway, or external credentials.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const child = require('node:child_process');
const {createHash} = require('node:crypto');
const hash = text => createHash('sha256').update(text).digest('hex');

function client(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'synthetic-review-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  fs.mkdirSync(path.join(dir, 'individual'), {mode: 0o700});
  const modulePath = path.join(dir, 'discretionary-mail.cjs');
  fs.copyFileSync(path.join(__dirname, 'discretionary-mail.cjs'), modulePath);
  const calls = [];
  const gateway = (host, args, options) => {
    assert.equal(host, '/usr/bin/ssh');
    assert.match(args.at(-1), / catalyst_distribution --claim$/);
    assert.equal(options.input.includes('@'), false);
    const request = JSON.parse(options.input);
    assert.deepEqual(Object.keys(request).sort(), ['destination','message','nonce','plan']);
    calls.push(request);
    if (gateway.withdraw) fs.writeFileSync(path.join(dir, 'policy.json'), '{"commissioned":false}');
    return {status: 0, stdout: JSON.stringify({
      permit: request.nonce, until: Math.floor(Date.now() / 1000) + 5, remaining_ms: 5000,
      ...gateway.answer,
    })};
  };
  t.mock.method(child, 'spawnSync', gateway);
  const {guard,messageDigest,bodyKey} = require(modulePath);
  const policy = {host:'example.invalid',operator:[],commissioned:true,
    hold:[bodyKey('previous incident')],links:[hash('https://example.invalid/frozen')]};
  const mail = {from:'Support <staff@example.invalid>',to:'one@example.invalid',
    subject:'Synthetic request',text:'Only for this person',html:'<p>Only for this person</p>'};
  function deliver(extra={},fields={}) {
    fs.writeFileSync(path.join(dir, 'policy.json'), JSON.stringify(policy), {mode: 0o600});
    const message = {...mail, ...fields};
    return guard(message,{to:[message.to],cc:[],bcc:[],...extra});
  }
  return {deliver, policy, calls, gateway, mail, messageDigest};
}

test('A local withdrawal while V2 consumes the claim stops the immediate handoff', t => {
  const {deliver, gateway, calls} = client(t);
  gateway.withdraw = true;
  assert.throws(() => deliver({distribution:hash('approved')}), /Message held/);
  assert.equal(calls.length,1);
});

test('No unclassified send, CC, group, repeated single sends or incident replay', t => {
  const {deliver,policy,calls} = client(t);
  const support = {individual:true};
  assert.throws(() => deliver(), /Message held/);
  deliver(support);
  for (const options of [{cc:['other@example.invalid']},{bcc:['other@example.invalid']},{to:['other@example.invalid']}]) {
    assert.throws(() => deliver({...support,...options}), /Message held/);
  }
  for (const message of [{to:'two@example.invalid'},{to:'a@example.invalid,b@example.invalid'},
    {subject:' PREVIOUS   incident '},{html:'<a href="https://example.invalid/frozen?key=x">same</a>'},
    {to:'two@example.invalid',text:'Changed text, identical HTML'},{to:'one@example.invalid\nBcc: x@example.invalid'}]) {
    assert.throws(() => deliver(support,message), /Message held/);
  }
  policy.commissioned = false;
  assert.throws(() => deliver({distribution:hash('approved')}), /Message held/);
  assert.equal(calls.length,0);
});

test('A plan binds a single destination to the reviewed content, sender and fresh gateway response', t => {
  const {deliver, gateway, calls, mail, messageDigest} = client(t);
  const plan = {distribution:hash('approved')};
  deliver(plan);
  assert.equal(calls[0].destination,hash(mail.to));
  assert.equal(calls[0].message,messageDigest(mail));
  for (const key of ['subject','text','html','from','replyTo']) {
    assert.notEqual(messageDigest({...mail,[key]:'changed'}),calls[0].message);
  }
  for (const fields of [{inReplyTo:'other'}, {attachments:[{}]}, {bcc:'group@example.invalid'}]) {
    assert.throws(() => deliver(plan,fields), /Message held/);
  }
  assert.throws(() => deliver({...plan,individual:true}), /Message held/);
  assert.equal(calls.length,1);
  for (const answer of [{permit:calls[0].nonce},{until:0},{remaining_ms:-1},{remaining_ms:10001}]) {
    gateway.answer = answer;
    assert.throws(() => deliver(plan), /Message held/);
  }
});

test('Alternate routing or content never reaches the reviewer or individual transport', t => {
  const {deliver, calls, mail} = client(t);
  for (const fields of [
    {envelope:{to:'other@example.invalid'}}, {raw:'Other mail'}, {alternatives:[{content:'Other'}]},
    {headers:{Bcc:'other@example.invalid'}}, {icalEvent:{}}, {sender:'other@example.invalid'},
    {text:{path:'local'}}, {html:Buffer.from('extra')}, {attachments:{length:0}},
    {to:[mail.to]}, {subject:['text']}, {from:{address:mail.to}}, {replyTo:'a\r\nBcc: b'},
    {references:'ref\r\nTo: other'}, {inReplyTo:'ref\r\nCc: other'},
  ]) {
    for (const options of [{distribution:hash('approved')}, {individual:true}]) {
      assert.throws(() => deliver(options, fields), /Message held/);
    }
  }
  assert.equal(calls.length,0);
  deliver({}, {inReplyTo:'<thread@example.invalid>',references:'<prior@example.invalid>',attachments:[]});
});
