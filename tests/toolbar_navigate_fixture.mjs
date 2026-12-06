import {connect} from './home_fixture.mjs';

const [endpoint, url, mode, browserEndpoint, targetId] = process.argv.slice(2);
const page = await connect(endpoint);
try {
  await page.send('Page.navigate', {url});
  if (mode === '--stop') {
    await new Promise(resolve => setTimeout(resolve, 2000));
    await page.send('Page.stopLoading');
  } else if (mode === '--switch') {
    const browser = await connect(browserEndpoint);
    try {
      await new Promise(resolve => setTimeout(resolve, 1000));
      const other = await browser.send('Target.createTarget', {url:'about:blank'});
      await browser.send('Target.activateTarget', {targetId:other.targetId});
      console.log('switched-to-idle', Date.now());
      await new Promise(resolve => setTimeout(resolve, 1800));
      await browser.send('Target.activateTarget', {targetId});
      console.log('switched-to-loading', Date.now());
      await new Promise(resolve => setTimeout(resolve, 1500));
      await page.send('Page.stopLoading');
      console.log('stopped', Date.now());
    } finally {
      browser.close();
    }
  }
} finally {
  page.close();
}
