// node outside/site/build-rate.mjs — makes rate_page.js from the survey page
// in outside/survey (index.html with survey.js put inside it), so the family
// sees the same page whether the clinic runs the survey on Vercel or on its
// own site. Run it after changing either file; the program's tests check
// that rate_page.js is the one this makes.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const survey = join(here, '..', 'survey');
export function build() {
  const html = readFileSync(join(survey, 'index.html'), 'utf8');
  const js = readFileSync(join(survey, 'survey.js'), 'utf8');
  if (js.includes('</script')) throw new Error('survey.js holds </script');
  const tag = '<script src="survey.js"></script>';
  if (html.split(tag).length !== 2) throw new Error('index.html: the script tag moved');
  const page = html.replace(tag, () => '<script>\n' + js + '</script>');
  return '// Made by build-rate.mjs from outside/survey/index.html and survey.js.\n'
    + '// Do not edit: change those two files and run `node build-rate.mjs`.\n'
    + 'export default ' + JSON.stringify(page) + ';\n';
}
if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  writeFileSync(join(here, 'rate_page.js'), build());
  console.log('rate_page.js: made');
}
