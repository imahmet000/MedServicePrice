(function(){
  "use strict";
  const $=(s,r=document)=>r.querySelector(s);
  function toast(message,type){
    let t=$("#toast");
    if(!t){t=document.createElement("div");t.id="toast";t.setAttribute("role","status");document.body.appendChild(t);}
    t.className="toast"+(type==="error"?" error":"");t.textContent=message;t.hidden=false;
    clearTimeout(t._h);t._h=setTimeout(()=>{t.hidden=true;},4500);
  }
  window.MSP={toast};
  const flash=sessionStorage.getItem("msp_flash");
  if(flash){sessionStorage.removeItem("msp_flash");toast(flash);}

  const form=$("#auth-form");
  if(form){
    const error=$("#form-error");
    const button=form.querySelector('button[type="submit"]');
    const label=button.innerHTML;
    const isRegister=document.body.dataset.page==="register";
    const field=n=>form.elements.namedItem(n);
    const holder=input=>input.closest(".password-row")||input;
    function setError(input,message){
      const box=holder(input);
      let e=box.parentNode.querySelector('.field-error[data-for="'+input.id+'"]');
      if(!message){if(e)e.remove();input.removeAttribute("aria-invalid");input.removeAttribute("aria-describedby");return;}
      if(!e){e=document.createElement("small");e.className="field-error";e.id="err-"+input.id;e.dataset.for=input.id;box.insertAdjacentElement("afterend",e);}
      e.textContent=message;input.setAttribute("aria-invalid","true");input.setAttribute("aria-describedby",e.id);
    }
    function check(input){
      const v=input.value,name=input.name;
      if(name==="first_name"&&!v.trim())return "Атыңызды енгізіңіз";
      if(name==="last_name"&&!v.trim())return "Тегіңізді енгізіңіз";
      if(name==="phone"&&v.trim()&&!(/^\+?[0-9 ()-]{7,20}$/.test(v.trim())&&(v.match(/\d/g)||[]).length>=7))return "Телефон пішімі: +7 777 123 45 67";
      if(name==="username"){if(!v.trim())return "Логинді енгізіңіз";if(isRegister&&v.trim().length<3)return "Логин кемінде 3 таңба болуы керек";}
      if(name==="password"){if(!v)return "Құпиясөзді енгізіңіз";if(isRegister&&v.length<8)return "Құпиясөз кемінде 8 таңба болуы керек";}
      if(name==="confirm"&&v!==field("password").value)return "Құпиясөздер сәйкес келмейді";
      return "";
    }
    const inputs=[...form.querySelectorAll("input")];
    inputs.forEach(i=>{
      i.addEventListener("blur",()=>{if(i.value||i.getAttribute("aria-invalid"))setError(i,check(i));});
      i.addEventListener("input",()=>{if(i.getAttribute("aria-invalid"))setError(i,check(i));error.textContent="";});
    });
    form.querySelector(".show-password").addEventListener("click",e=>{
      const input=$("#password");
      input.type=input.type==="password"?"text":"password";
      e.currentTarget.textContent=input.type==="password"?"Көрсету":"Жасыру";
      e.currentTarget.setAttribute("aria-label",input.type==="password"?"Құпиясөзді көрсету":"Құпиясөзді жасыру");
    });
    form.addEventListener("submit",async e=>{
      e.preventDefault();error.textContent="";
      let first=null;
      inputs.forEach(i=>{const m=check(i);setError(i,m);if(m&&!first)first=i;});
      if(first){first.focus();return;}
      button.disabled=true;button.textContent="Күте тұрыңыз…";
      try{
        const payload={username:field("username").value.trim(),password:field("password").value};
        if(isRegister){payload.first_name=field("first_name").value.trim();payload.last_name=field("last_name").value.trim();payload.phone=field("phone").value.trim();}
        const response=await fetch(isRegister?"/api/register":"/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
        const data=await response.json();
        if(!response.ok){
          if(response.status===409){setError(field("username"),"Бұл логин бос емес. Басқа логин таңдаңыз");field("username").focus();}
          else if(response.status===401){setError(field("password"),"Логин немесе құпиясөз қате. Қайта көріңіз");field("password").value="";field("password").focus();}
          else error.textContent=(data.error||"Қате пайда болды")+". Қайта көріңіз.";
          return;
        }
        sessionStorage.setItem("msp_flash",isRegister?"Тіркелу сәтті аяқталды. Қош келдіңіз!":"Жүйеге кірдіңіз");
        let target="/index.html";
        try{const me=await (await fetch("/api/me")).json();if(me.role==="partner")target="/cabinet.html";}catch(_){}
        location.assign(target);
      }catch(_){error.textContent="Серверге қосылу мүмкін болмады. Интернетті тексеріп, қайта көріңіз.";}
      finally{button.disabled=false;button.innerHTML=label;}
    });
  }else{
    fetch("/api/me").then(r=>r.ok?r.json():Promise.reject()).then(data=>{
      const name=$("#account-name");
      if(name)name.textContent=[data.first_name,data.last_name].filter(Boolean).join(" ")||data.username;
      const nav=$(".topbar nav");
      if(nav&&data.role==="partner"&&!nav.querySelector('[href="cabinet.html"]')){const a=document.createElement("a");a.href="cabinet.html";a.textContent="Кабинет";if(document.body.dataset.page==="cabinet")a.className="active";nav.appendChild(a);}
    }).catch(()=>location.assign("/login.html"));
    const logout=$("#logout");
    if(logout)logout.addEventListener("click",async()=>{
      logout.disabled=true;
      try{await fetch("/api/logout",{method:"POST"});}catch(_){}
      sessionStorage.setItem("msp_flash","Сіз жүйеден шықтыңыз");
      location.assign("/login.html");
    });
    document.addEventListener("keydown",e=>{
      if(e.key==="/"&&!/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)){const q=$("#query")||$('input[name="q"]');if(q){e.preventDefault();q.focus();}}
    });
  }
})();
