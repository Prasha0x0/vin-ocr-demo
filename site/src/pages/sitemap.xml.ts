import config,{routes} from '../../site.config.mjs';
export function GET(){return new Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+routes.map(r=>'<url><loc>https://'+config.domain+r+'</loc></url>').join('')+'</urlset>',{headers:{'Content-Type':'application/xml'}})}
