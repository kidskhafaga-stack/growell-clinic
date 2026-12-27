// node outside/site/build-rate.mjs — makes rate_page.js from the survey page
// (and site_js.js from site.js — see buildSiteJs below)
// in outside/survey (index.html with survey.js put inside it), so the family
// sees the same page whether the clinic runs the survey on Vercel or on its
// own site or on the parents' page. Run it after changing either file; the
// program's tests check that both rate_page.js files are the one this makes.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const survey = join(here, '..', 'survey');
function page_() {
  const html = readFileSync(join(survey, 'index.html'), 'utf8');
  const js = readFileSync(join(survey, 'survey.js'), 'utf8');
  if (js.includes('</script')) throw new Error('survey.js holds </script');
  const tag = '<script src="survey.js"></script>';
  if (html.split(tag).length !== 2) throw new Error('index.html: the script tag moved');
  return html.replace(tag, () => '<script>\n' + js + '</script>');
}
export function build() {
  const page = page_();
  return '// Made by build-rate.mjs from outside/survey/index.html and survey.js.\n'
    + '// Do not edit: change those two files and run `node build-rate.mjs`.\n'
    + 'export default ' + JSON.stringify(page) + ';\n';
}
// site_js.js: site.js as one string, so the Worker serves it at /site.js
// (WEBSITE_PLAN.md م-٦) and the clinic's pages never need a new copy — the
// next site.js comes with the next Worker upload.
export function buildSiteJs() {
  const js = readFileSync(join(here, 'site.js'), 'utf8');
  return '// Made by build-rate.mjs from site.js.\n'
    + '// Do not edit: change site.js and run `node build-rate.mjs`.\n'
    + 'export default ' + JSON.stringify(js) + ';\n';
}
// worker.js with the page put between its <rate-page> marks.
export function inParents(src) {
  const re = /(\/\/ <rate-page>\n)[\s\S]*?(\/\/ <\/rate-page>)/;
  if (!re.test(src)) throw new Error('outside/parents/worker.js: the <rate-page> marks moved');
  const page = page_();
  return src.replace(re, (_, a, b) => a + 'const RATE_PAGE = ' + JSON.stringify(page) + '\n' + b);
}
if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  writeFileSync(join(here, 'rate_page.js'), build());
  writeFileSync(join(here, 'site_js.js'), buildSiteJs());
  // The parents' page (outside/parents, PARENTS_ONLINE_PLAN.md أ-٦) serves
  // the very same page at /rate/ — inside worker.js itself, because the IT
  // pastes that one file into Cloudflare.
  const worker = join(here, '..', 'parents', 'worker.js');
  writeFileSync(worker, inParents(readFileSync(worker, 'utf8')));
  console.log('rate_page.js, site_js.js and outside/parents/worker.js: made');
}
