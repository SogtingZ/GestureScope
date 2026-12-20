import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import path from 'node:path'
import fs from 'node:fs/promises'
const browser=await chromium.launch({executablePath:process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
try{
 const p=await browser.newPage()
 await p.goto(pathToFileURL(path.resolve('../docs/guide/index.html')).href)
 await p.emulateMedia({media:'print'})
 await p.evaluate(()=>document.fonts.ready)
 const gaps=await p.evaluate(()=>[...document.querySelectorAll('footer')].map(f=>Math.round(f.getBoundingClientRect().top-f.previousElementSibling.getBoundingClientRect().bottom)))
 console.log('Page margins above footers (CSS px)',gaps)
 const doc=await p.pdf({printBackground:true,preferCSSPageSize:true,tagged:true,outline:true})
 await fs.mkdir('../output/pdf',{recursive:true})
 await fs.writeFile('../output/pdf/GestureScope-Guide.pdf',doc)
 if(gaps.some(gap=>gap<9))throw Error('Adjust page spacing before publishing')
 await fs.mkdir('public',{recursive:true})
 await fs.writeFile('public/guide.pdf',doc)
}finally{await browser.close()}
