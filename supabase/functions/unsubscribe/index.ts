/**
 * Supabase Edge Function: unsubscribe
 *
 * Handles unsubscribe requests from newsletter email footer links.
 * URL: https://YOUR_PROJECT.supabase.co/functions/v1/unsubscribe?token=UUID
 *
 * Sets confirmed=false for the subscriber matching the token.
 * Returns a plain HTML page confirming unsubscription.
 *
 * Deploy with:
 *   supabase functions deploy unsubscribe
 */

import { createClient } from 'https://esm.sh/@supabase/supabase-js@2';

const corsHeaders = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type',
};

Deno.serve(async (req: Request) => {
  // Handle CORS preflight
  if (req.method === 'OPTIONS') {
    return new Response('ok', { headers: corsHeaders });
  }

  const url = new URL(req.url);
  const token = url.searchParams.get('token');

  if (!token) {
    return htmlResponse(
      'Invalid link',
      'This unsubscribe link is missing a token. Please use the link from your email.',
      false
    );
  }

  // Use service role key to bypass RLS
  const supabaseUrl = Deno.env.get('SUPABASE_URL') ?? '';
  const serviceKey = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') ?? '';
  const supabase = createClient(supabaseUrl, serviceKey);

  const { data, error } = await supabase
    .from('subscribers')
    .update({ confirmed: false })
    .eq('unsubscribe_token', token)
    .select('email');

  if (error) {
    console.error('Unsubscribe error:', error);
    return htmlResponse(
      'Something went wrong',
      'We could not process your unsubscribe request. Please try again or reply to any 3AI Real email.',
      false
    );
  }

  if (!data || data.length === 0) {
    return htmlResponse(
      'Already unsubscribed',
      'This email address is not on our list (or was already unsubscribed).',
      true
    );
  }

  const email = data[0]?.email ?? 'your address';
  return htmlResponse(
    'You\'re unsubscribed',
    `${email} has been removed from 3AI Real. No more emails. No hard feelings.`,
    true
  );
});

function htmlResponse(title: string, message: string, success: boolean): Response {
  const accentColor = success ? '#00ff88' : '#ff4444';
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${title} — 3AI Real</title>
  <style>
    body { margin: 0; padding: 0; background: #0d0d0d; color: #e0e0e0;
           font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
           display: flex; align-items: center; justify-content: center;
           min-height: 100vh; }
    .card { max-width: 480px; padding: 48px 40px; background: #111;
            border: 1px solid #1e1e1e; border-top: 3px solid ${accentColor};
            border-radius: 6px; text-align: center; }
    .logo { font-size: 22px; font-weight: 800; color: #fff; margin-bottom: 24px; }
    .logo span { color: ${accentColor}; }
    h1 { font-size: 20px; color: ${accentColor}; margin-bottom: 16px; }
    p { font-size: 15px; color: #aaa; line-height: 1.6; margin-bottom: 24px; }
    a { color: ${accentColor}; text-decoration: none; font-size: 13px; }
  </style>
</head>
<body>
  <div class="card">
    <div class="logo">3AI <span>Real</span></div>
    <h1>${title}</h1>
    <p>${message}</p>
    <a href="https://your-github-pages-url">← Back to 3AI Real</a>
  </div>
</body>
</html>`;

  return new Response(html, {
    status: 200,
    headers: { ...corsHeaders, 'Content-Type': 'text/html; charset=utf-8' },
  });
}
