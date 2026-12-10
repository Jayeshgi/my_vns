const { chromium } = require('playwright');
const { readFileSync } = require('node:fs');
const assert = require('node:assert/strict');

async function run() {
  const browser = await chromium.launch({executablePath:process.env.TEST_CHROME});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(12000);
    const {TEST_ORIGIN,TEST_PHONE,TEST_INBOX} = process.env;
    await page.route('http://127.0.0.1:8766/**', async route => {
      const path = new URL(route.request().url()).pathname + new URL(route.request().url()).search;
      await route.fulfill({response: await route.fetch({url: TEST_ORIGIN + path})});
    });
    const button = name=>page.getByRole('button',{name,exact:true});
    const fill = (name,value)=>page.getByRole('textbox',{name,exact:true}).fill(value);
    async function signIn(signup=false){
      await page.goto('http://127.0.0.1:8766');
      if (signup) await button('Sign up').click();
      await fill('Email address',TEST_PHONE+'@example.com');
      if (signup) await page.getByLabel('New password',{exact:true}).fill('Ginger canoe drifts past seven hills');
      else await button('Use an email code').click();
      await button('Request code').click();
      await page.getByText('Verification code',{exact:true}).waitFor();
      await fill('Verification code',readFileSync(TEST_INBOX,'utf8'));
      await button(signup?'Verify and create account':'Verify and sign in').click();
    }
    const firstRequest=Date.now();
    await signIn(true);
    for (const [label,value] of Object.entries({Name:'Example owner',City:'Kalyan',Address:'Example road',Pincode:'421301'})) await fill(label,value);
    await button('Create profile').click();
    const plate = 'MH05QA'+TEST_PHONE.slice(-4);
    await fill('Registration number',plate);
    await button('Select Brand').click(); await fill('Search Brand','hon'); await button('HONDA').click();
    await button('Select Model').click(); await button('CITY').click();
    await button('Select Brand').click(); await button('TATA').click();
    await button('Select Model').click(); assert.equal(await button('CITY').count(),0);
    await button('Other / not listed').click(); await fill('Enter Model','Vintage model');
    await button('Choose a plan').click();
    await page.getByRole('button',{name:new RegExp('Checkout '+TEST_PHONE)}).click();
    await button('Review registration').click();
    await page.getByText(plate,{exact:true}).waitFor();
    await button('Confirm registration').click();
    await button('Resume checkout').waitFor();
    assert.doesNotMatch(await page.locator('body').innerText(), /subscription[_ ]id|plan[_ ]id|created[_ ]at/i);
    await button('Profile').click();
    await button('Change password').click();
    await page.getByLabel('Current password',{exact:true}).fill('Ginger canoe drifts past seven hills');
    await page.getByLabel('New password',{exact:true}).fill('Green tea beside the old lighthouse');
    await button('Save password').click();
    await page.getByText('Password changed. Other sessions have been signed out.').waitFor();
    await page.getByText('Email verified',{exact:true}).waitFor();
    async function reviewApi(path, method='GET', body) {
      const reply=await fetch(TEST_ORIGIN+'/api/v1'+path,{
        method,body:JSON.stringify(body),
        headers:{Authorization:'Bearer '+process.env.TEST_REVIEWER_TOKEN,'Content-Type':'application/json'}
      });
      assert.ok(reply.ok,await (reply.ok?Promise.resolve(''):reply.text()));
      return reply.json();
    }
    const claims=await reviewApi('/vehicles/claims');
    const claim=claims.find(item=>item.plate_number===plate);
    assert.ok(claim);
    await reviewApi('/vehicles/'+claim.vehicle_id+'/review','PATCH',{decision:'VERIFIED'});
    await reviewApi('/public/alerts','POST',{plate_number:plate,alert_type:'ACCIDENT',severity:'SEVERE'});
    await button('View pending vehicle alerts (1)').waitFor({timeout:35000});
    await button('View pending vehicle alerts (1)').click();
    await page.getByText('Vehicle alerts',{exact:true}).waitFor();
    await button('Resolve alert').click();
    await page.getByText('No pending vehicle alerts.',{exact:true}).waitFor();
    // The interval that refreshed notifications usually also spans the OTP resend cooldown.
    const requestElapsed=Date.now()-firstRequest;
    if(requestElapsed<31000) await page.waitForTimeout(31000-requestElapsed);
    await signIn();
    await button(plate).waitFor();
    await page.reload();
    await fill('Email address',TEST_PHONE+'@example.com');
    await page.getByLabel('Password',{exact:true}).fill('Green tea beside the old lighthouse');
    await button('Sign in with password').click();
    await button(plate).click();
    await button('Resume checkout').click();
    await page.getByText('Amount',{exact:true}).waitFor();
    console.log('Passed browser onboarding, brand change, custom model, review, email verification, in-app alert notification, email sign-in, returning garage and resumed checkout.');
  } finally { await browser.close(); }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
