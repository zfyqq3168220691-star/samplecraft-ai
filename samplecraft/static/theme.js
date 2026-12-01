/* Applied before stylesheets: no remote fonts, no account or business data. */
window.SampleCraftTheme=(()=>{
 const key='samplecraft-ui-style',styles={default:'默认风格',linear:'Linear 风格'};
 function selected(){try{return Object.hasOwn(styles,localStorage.getItem(key))?localStorage.getItem(key):'default';}catch{return 'default';}}
 function apply(value,remember=false){
  const name=Object.hasOwn(styles,value)?value:'default';document.documentElement.dataset.style=name;
  let saved=true;if(remember)try{localStorage.setItem(key,name);}catch{saved=false;}
  document.querySelectorAll('[data-style-switcher]').forEach(select=>{select.value=name;});
  window.dispatchEvent(new CustomEvent('samplecraft:theme-changed',{detail:{style:name}}));return saved;
 }
 function control(){
  const label=document.createElement('label');label.className='style-control';
  const title=document.createElement('span');title.className='style-control-label';title.textContent='界面风格';
  const select=document.createElement('select');select.id='style-switcher';select.dataset.styleSwitcher='';select.setAttribute('aria-label','界面风格');
  Object.entries(styles).forEach(([value,text])=>{const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);});select.value=document.documentElement.dataset.style||'default';
  const notice=document.createElement('span');notice.className='style-announcement';notice.setAttribute('role','status');
  select.onchange=()=>{const saved=apply(select.value,true);notice.classList.toggle('is-visible',!saved);notice.textContent='已切换至'+styles[select.value]+(saved?'':'，浏览器未允许保存，本次浏览有效');};label.append(title,select,notice);return label;
 }
 apply(selected());window.addEventListener('storage',event=>{if(event.key===key)apply(selected());});
 return {apply,control};
})();
