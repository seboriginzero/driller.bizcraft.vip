'use strict';

require('dotenv').config();
const path = require('path');
const express = require('express');
const nodemailer = require('nodemailer');

const app = express();
const PORT = Number(process.env.PORT || 3092);
const HOST = process.env.HOST || '127.0.0.1';

app.disable('x-powered-by');
app.use(express.json({ limit: '32kb' }));
app.use(express.urlencoded({ extended: false, limit: '32kb' }));
app.use(express.static(path.join(__dirname, 'public'), {
  maxAge: '1h',
  setHeaders(res, filePath) {
    if (filePath.endsWith('.html')) {
      res.setHeader('Cache-Control', 'public, max-age=0, must-revalidate');
    }
  }
}));

function sanitizeHeader(value, maxLen = 120) {
  return String(value || '')
    .replace(/[\r\n]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, maxLen);
}

function isValidEmail(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email) && email.length <= 254;
}

const ALLOWED_TOPICS = new Set([
  'Booking / Live Show',
  'Film / Casting',
  'Music / Feature',
  'Press / General'
]);

app.get('/api/health', (_req, res) => {
  res.status(200).json({ ok: true, service: 'driller-bizcraft-vip' });
});

app.head('/api/health', (_req, res) => {
  res.status(200).end();
});

app.post('/api/contact', async (req, res) => {
  try {
    const body = req.body || {};

    // Honeypot spam trap
    if (String(body.website || '').trim() !== '') {
      return res.status(200).json({ ok: true });
    }

    const name = sanitizeHeader(body.name, 80);
    const email = sanitizeHeader(body.email, 254);
    const topic = ALLOWED_TOPICS.has(body.topic) ? body.topic : 'Press / General';
    const message = String(body.message || '').trim().slice(0, 3000);

    if (!name || !isValidEmail(email) || message.length < 10) {
      return res.status(400).json({
        ok: false,
        error: 'Please enter your name, a valid email address, and a message of at least 10 characters.'
      });
    }

    const smtpHost = process.env.SMTP_HOST;
    const smtpPort = Number(process.env.SMTP_PORT || 465);
    const smtpSecure = String(process.env.SMTP_SECURE || 'true').toLowerCase() === 'true';
    const smtpUser = process.env.SMTP_USER;
    const smtpPass = process.env.SMTP_PASS;
    const toEmail = process.env.CONTACT_TO_EMAIL || smtpUser;
    const fromEmail = process.env.CONTACT_FROM_EMAIL || smtpUser;

    if (!smtpHost || !smtpUser || !smtpPass) {
      return res.status(503).json({
        ok: false,
        error: 'Contact email is not configured on the server yet.'
      });
    }

    const transporter = nodemailer.createTransport({
      host: smtpHost,
      port: smtpPort,
      secure: smtpSecure,
      auth: { user: smtpUser, pass: smtpPass },
      tls: { rejectUnauthorized: true }
    });

    const subject = sanitizeHeader(`[DRILLER] ${topic}: ${name}`, 120);
    const text = [
      'New message from driller.bizcraft.vip',
      '',
      `Name: ${name}`,
      `Email: ${email}`,
      `Inquiry: ${topic}`,
      '',
      'Message:',
      message
    ].join('\n');

    await transporter.sendMail({
      from: `DRILLER Hub <${fromEmail}>`,
      to: toEmail,
      replyTo: email,
      subject,
      text
    });

    return res.status(200).json({ ok: true });
  } catch (err) {
    console.error('[driller-api] POST /api/contact failed:', err.message);
    return res.status(500).json({ ok: false, error: 'Could not send message right now. Please try again shortly.' });
  }
});

app.listen(PORT, HOST, () => {
  console.log(`[driller-api] listening on http://${HOST}:${PORT}`);
});
