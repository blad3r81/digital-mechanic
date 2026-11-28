import {cpSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';

// Only browser assets are shipped. API, documents and state stay on the existing server.
mkdirSync('vercel-dist/static', {recursive:true});
cpSync('app/static','vercel-dist/static',{recursive:true,filter:path=>!path.includes('runtime-test')&&!path.endsWith('mobile-preview.html')});
const html=readFileSync('app/static/index.html','utf8').replace(/"(\/static\/[^"?]+)"/g,(match,url)=>{
  const digest=createHash('sha256').update(readFileSync('app'+url)).digest('hex').slice(0,12);
  return `"${url}?v=${digest}"`;
});
writeFileSync('vercel-dist/index.html',html);
console.log('Built static interface; private PDFs and credentials are excluded.');
