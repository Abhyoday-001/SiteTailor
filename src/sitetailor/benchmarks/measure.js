(() => {const W=innerWidth,vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>1&&r.height>1&&s.visibility!='hidden'&&+s.opacity>0.05},own=e=>[...e.childNodes].some(n=>n.nodeType==3&&n.data.trim().length>2);
const T=[...document.querySelectorAll('body *')].filter(e=>own(e)&&vis(e)).map(e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return{y:r.y+scrollY,x:r.x,px:parseFloat(s.fontSize),w:+s.fontWeight,n:e.innerText.trim().length,t:e.tagName}}).filter(t=>t.x>=0&&t.x<W&&t.n>2);
const hero=T.filter(t=>t.y<900&&t.y>40&&t.n>5).sort((a,b)=>b.px-a.px)[0]||{};const h2=T.filter(t=>t.y>700&&t.px>=24&&t.n>4&&t.n<90).map(t=>t.px).sort((a,b)=>a-b);
const p=T.filter(t=>t.n>60).map(t=>t.px).sort((a,b)=>a-b);const H=document.documentElement.scrollHeight;
const hsv=c=>{const m=(c.match(/[\d.]+/g)||[]).map(Number);if(m.length<3||(m.length>3&&m[3]<.5))return null;const M=Math.max(m[0],m[1],m[2]),k=Math.min(m[0],m[1],m[2]);return{s:M?(M-k)/M:0,v:M/255}};
let strong=new Set,dark=new Set,pic=new Set;for(const e of document.querySelectorAll('body *')){if(!vis(e))continue;const r=e.getBoundingClientRect(),s=getComputedStyle(e),c=hsv(s.backgroundColor);const add=(S)=>{for(let y=Math.max(0,r.y+scrollY);y<Math.min(H,r.bottom+scrollY);y+=20)S.add(Math.round(y/20))};
if(r.width>.9*W&&r.height>80&&r.height<H*.8&&c){if(c.s>.45&&c.v>.3)add(strong);else if(c.v<.3)add(dark)}
if(r.width>.25*W&&r.height>150&&(/^(IMG|VIDEO|CANVAS)$/.test(e.tagName)||s.backgroundImage.includes('url(')))add(pic)}
const nav=new Set([...document.querySelectorAll('header a, nav a, [class*=header] a, [class*=nav] a')].filter(e=>{const r=e.getBoundingClientRect();return vis(e)&&r.y<160&&r.y>=0&&e.innerText.trim().length>2}).map(e=>e.innerText.trim())).size;
const q=(a,f)=>a.length?a[Math.floor(a.length*f)]:null,n=Math.ceil(H/20);
return JSON.stringify({host:location.hostname,h1px:hero.px,h1w:hero.w,h1chars:hero.n,h2px:q(h2,.5),body:q(p,.5),ratio:+(hero.px/(q(p,.5)||16)).toFixed(1),nav,headings:h2.length,screens:+(H/900).toFixed(1),strong:Math.round(100*strong.size/n),dark:Math.round(100*dark.size/n),pics:Math.round(100*pic.size/n)})})()
