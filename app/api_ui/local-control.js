// Operator session is held only in memory. No local requests until explicit opt-in.
const GATEWAY='http://127.0.0.1:4173/__local/';
export function mountLocalControl({navigate,descriptions,getState,staleAfterMs,initialTab}){
  const nav=document.createElement('button');nav.type='button';nav.className='nav-tab';nav.dataset.tab='local-control';nav.setAttribute('aria-controls','local-control');nav.textContent='Kontrol & Koneksi';
  document.querySelector('.tabs').append(nav);
  descriptions['local-control']='Akses pengoperasian khusus operator di lokasi alat.';
  nav.onclick=()=>navigate('local-control');
  const panel=document.createElement('section');panel.id='local-control';panel.className='tab-panel';panel.setAttribute('aria-label','Kontrol dan Koneksi');
  panel.innerHTML=`
  <article class="card lc-main"><div class="card-top"><div><h2>Akses operator lokal</h2><p class="muted">Pemantauan tetap tersedia untuk semua pengunjung. Pengoperasian hanya untuk petugas di lokasi.</p></div><span class="chip" id="lc-ready">TERKUNCI</span></div>
  <div class="lc-target"><label for="lc-token">Kode sesi sementara</label><input type="password" id="lc-token" autocomplete="off" spellcheck="false" placeholder="Kode dari terminal operator"><button class="button primary" id="lc-connect" type="button">Hubungkan lokal</button><button class="button subtle" id="lc-disconnect" type="button" hidden>Akhiri sesi</button></div>
  <p class="muted" id="lc-session-message" role="status" aria-live="polite">Kontrol belum diaktifkan.</p></article>
  <div id="lc-details" hidden>
  <article class="card lc-main"><div class="card-top"><div><h2>Kontrol ESP32</h2><p class="muted">Perintah melalui jaringan lokal operator. Status dibaca langsung dari perangkat.</p></div><span class="chip" id="lc-esp-badge">MENUNGGU</span></div>
  <div class="lc-target"><span>Alamat perangkat: <strong id="lc-ip">—</strong></span></div>
  <div class="lc-actual"><span>Mode: <b id="lc-mode">—</b></span><span>Pompa terlapor: <b id="lc-pump-actual">—</b></span><span>Target pintu: <b id="lc-gate-actual">—</b></span><span>Hulu / hilir: <b id="lc-levels">—</b></span></div>
  <div class="lc-actions"><button class="button primary" data-action="start" disabled>START</button><button class="button lc-stop" data-action="stop" disabled>STOP</button><button class="button subtle" data-action="reset" disabled>RESET</button></div>
  <div class="lc-slider"><label for="lc-pump">Setelan pompa <b id="lc-pump-value">—</b></label><div><input type="range" min="0" max="100" step="1" value="0" id="lc-pump" disabled><button class="button subtle" data-action="pump" disabled>Kirim pompa</button></div></div>
  <div class="lc-slider"><label for="lc-gate">Target bukaan pintu <b id="lc-gate-value">—</b></label><div><input type="range" min="0" max="100" step="1" value="0" id="lc-gate" disabled><button class="button subtle" data-action="gate" disabled>Kirim pintu</button></div></div>
  <p class="muted" id="lc-message" role="status" aria-live="polite">Tidak ada perintah dikirim.</p>
  <p class="muted lc-warning">Operator harus berada dekat alat. STOP mematikan pompa dan menggerakkan pintu menutup ke 0%; bukan pemutus daya darurat. Pastikan lintasan pintu aman. Bukaan adalah target berbasis durasi, bukan posisi terukur. RESET memerlukan level hulu di bawah 5,5 cm. Gateway membatasi pengoperasian pada level valid di bawah 7 cm (kecuali STOP dan setelan pompa 0 pada IDLE/AUTO). Gunakan pengaman fisik bila perlu. Menutup sesi tidak menghentikan alat.</p></article>
  <article class="card lc-flow"><div class="card-top"><div><h2>Alur data</h2><p class="muted">Pemantauan dan kontrol lokal berjalan secara terpisah.</p></div><span class="chip" id="lc-data-badge">MENUNGGU</span></div><div class="lc-pipeline"><span>ESP32</span><b>→</b><span>MQTT</span><b>→</b><span>Inferensi ML</span><b>→</b><span>Firebase</span><b>→</b><span>Dashboard</span></div></article>
  <div class="lc-connections"><article class="card"><h2>ESP32 (lokal)</h2><strong id="lc-esp-state">—</strong><p class="muted">Respons langsung perangkat.</p></article><article class="card"><h2>Firebase</h2><strong id="lc-db-state">—</strong><p class="muted">Status pembacaan hasil pemantauan.</p></article><article class="card"><h2>Inferensi ML</h2><strong id="lc-ml-state">—</strong><p class="muted">Kebaruan keluaran, bukan pengujian MQTT langsung.</p></article></div></div>`;
  document.querySelector('main footer').before(panel);
  const css=document.createElement('style');css.textContent=`#local-control [hidden]{display:none!important}#local-control .lc-main,#local-control .lc-flow{margin-bottom:18px}#local-control .lc-target,#local-control .lc-actual,#local-control .lc-actions{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin:16px 0}#local-control .lc-target input{padding:10px 12px;min-width:220px;max-width:100%;border:1px solid var(--border);border-radius:9px;color:var(--text);background:var(--panel)}#local-control .lc-actual{padding:12px 0;border-bottom:1px solid var(--border);color:var(--muted)}#local-control .lc-actual b{color:var(--text)}#local-control .lc-actions .button{min-width:96px}#local-control .lc-stop{background:#a83d16;color:white;border-color:#a83d16}#local-control .lc-slider{max-width:650px;margin:18px 0}#local-control .lc-slider label{display:block;color:var(--muted);margin-bottom:7px}#local-control .lc-slider label b{color:var(--text);margin-left:9px}#local-control .lc-slider>div{display:flex;align-items:center;gap:16px}#local-control input[type=range]{flex:1;min-width:0;accent-color:var(--accent)}#local-control .lc-warning{border-top:1px solid var(--border);padding-top:12px}#local-control .lc-connections{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}#local-control .lc-connections strong{font-size:19px}#local-control .lc-pipeline{display:flex;flex-wrap:wrap;align-items:center;gap:10px}#local-control .lc-pipeline span{padding:12px;background:var(--panel-raised);border:1px solid var(--border);border-radius:9px}#local-control :disabled{opacity:.45;cursor:not-allowed}@media(max-width:900px){#local-control .lc-connections{grid-template-columns:1fr}}`;
  document.head.append(css);
  const $=s=>panel.querySelector(s),set=(s,v)=>$(s).textContent=v;
  let token='',session=null,device=null,busy=false,polling=false,connecting=false,generation=0,readAt=0,initialized={pump:false,gate:false};
  const percent=v=>Number.isFinite(v)?`${v} %`:'—';
  const level=v=>Number.isFinite(v)?v.toFixed(1)+' cm':'—';
  async function request(path,body={},key=token){
    const res=await fetch(GATEWAY+path,{method:'POST',mode:'cors',targetAddressSpace:'loopback',credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',headers:{'Content-Type':'application/json','X-Local-Token':key},body:JSON.stringify(body),signal:AbortSignal.timeout(11000)});
    const data=await res.json();if(!res.ok){const e=Error(data.error||'Permintaan gagal.');e.status=res.status;throw e;}return data;
  }
  function disconnect(message='Sesi diakhiri. Tidak ada perintah STOP otomatis.'){
    generation++;token='';session=null;device=null;readAt=0;initialized={pump:false,gate:false};
    $('#lc-token').value='';$('#lc-token').disabled=false;$('#lc-connect').hidden=false;$('#lc-disconnect').hidden=true;$('#lc-details').hidden=true;
    set('#lc-ready','TERKUNCI');set('#lc-session-message',message);buttons();
  }
  function buttons(){
    const recent=!!device&&Date.now()-readAt<5000;
    const safe=recent&&['level_hulu','level_hilir'].every(k=>Number.isFinite(device[k])&&device[k]>=0&&device[k]<7)&&device.kondisi!=='LUAP';
    const mode=recent?device.mode:'';
    const active=!!session?.enabled&&!busy;
    for(const b of panel.querySelectorAll('[data-action]')){
      const a=b.dataset.action;
      const allowed=a==='stop'||(a==='start'&&safe&&mode==='IDLE')||(a==='reset'&&safe&&device.level_hulu<5.5&&['STOP','ALARM'].includes(mode))||(a==='pump'&&recent&&['IDLE','AUTO'].includes(mode)&&initialized.pump&&(safe||Number($('#lc-pump').value)===0))||(a==='gate'&&safe&&['IDLE','AUTO'].includes(mode)&&initialized.gate);
      b.disabled=!active||!allowed;
    }
    $('#lc-pump').disabled=!active||!recent||!['IDLE','AUTO'].includes(mode);
    $('#lc-gate').disabled=!active||!safe||!['IDLE','AUTO'].includes(mode);
    $('#lc-disconnect').disabled=busy;
  }
  function update(){
    if(!session)return;
    const state=getState(),latest=state.latest,db=state.connected===true,read=Boolean(state.reads?.latest),fresh=db&&!state.errors?.latest&&Number.isFinite(latest?.timestamp)&&Date.now()-latest.timestamp<=staleAfterMs&&latest.status!=='data_kedaluwarsa';
    const recent=!!device&&Date.now()-readAt<5000;
    set('#lc-ready',session.enabled?'SESI OPERATOR':'HANYA BACA');set('#lc-esp-badge',recent?'TERHUBUNG':'BELUM TERVERIFIKASI');set('#lc-esp-state',recent?'Terhubung lokal':'Tidak ada status baru');
    set('#lc-db-state',db&&!state.errors?.latest&&read?'Terhubung':db?'Menunggu data':'Belum terverifikasi');
    set('#lc-data-badge',fresh?'DATA BARU':'TIDAK ADA DATA BARU');set('#lc-ml-state',fresh?({ok:'Keluaran diterima',mengumpulkan_data:'Mengumpulkan data',sistem_tidak_aktif:'Sistem tidak aktif',sensor_tidak_valid:'Sensor tidak valid'})[latest.status]||'Keluaran diterima':'Belum terverifikasi');
    set('#lc-mode',recent?device.mode:'—');set('#lc-pump-actual',percent(recent?device.pompa_pct:null));set('#lc-gate-actual',percent(recent?device.pintu_pct:null));set('#lc-levels',recent?`${level(device.level_hulu)} / ${level(device.level_hilir)}`:'—');buttons();
  }
  async function poll(){
    if(!session||polling||busy)return;polling=true;const gen=generation;
    try{const res=await request('status');if(gen!==generation)return;device=res.device;readAt=Date.now();
      for(const [key,field] of [['pump','pompa_pct'],['gate','pintu_pct']])if(!initialized[key]&&Number.isFinite(device[field])){$('#lc-'+key).value=Math.round(device[field]);set('#lc-'+key+'-value',percent(Number($('#lc-'+key).value)));initialized[key]=true;}
    }catch(e){if(gen!==generation)return;device=null;readAt=0;if(e.status===403)disconnect('Sesi kedaluwarsa atau tidak sah. Hubungkan ulang melalui terminal.');}
    finally{polling=false;update();}
  }
  $('#lc-connect').onclick=async()=>{
    if(connecting||session)return;const key=$('#lc-token').value.trim();if(!key){set('#lc-session-message','Masukkan kode sesi dari terminal operator.');return;}
    connecting=true;$('#lc-connect').disabled=true;set('#lc-session-message','Menghubungkan. Izinkan akses jaringan lokal jika diminta browser.');
    try{const res=await request('session',{},key);if(res.service!=='aquaflow-local'||res.contract!=='v3.3-cm'||typeof res.enabled!=='boolean')throw Error('Versi gateway tidak sesuai. Gunakan patch v2.6.');generation++;token=key;session=res;$('#lc-token').value='';$('#lc-token').disabled=true;$('#lc-connect').hidden=true;$('#lc-disconnect').hidden=false;$('#lc-details').hidden=false;set('#lc-ip',res.ip);set('#lc-session-message',res.enabled?'Sesi operator aktif.':'Sesi pemeriksaan hanya baca.');await poll();}
    catch(e){disconnect(e.status===403?'Kode sesi salah atau kedaluwarsa.':'Tidak dapat terhubung. Periksa gateway v2.6 dan izin browser.');}
    finally{connecting=false;$('#lc-connect').disabled=false;}
  };
  $('#lc-disconnect').onclick=()=>disconnect();
  for(const key of ['pump','gate'])$('#lc-'+key).oninput=()=>{set('#lc-'+key+'-value',percent(Number($('#lc-'+key).value)));buttons();};
  for(const b of panel.querySelectorAll('[data-action]'))b.onclick=async()=>{
    if(b.disabled||busy||!session?.enabled)return;const action=b.dataset.action,body={action};if(['pump','gate'].includes(action))body.value=Number($('#lc-'+action).value);
    if(action!=='stop'&&!window.confirm(`Kirim ${action.toUpperCase()}${'value' in body?' '+body.value+'%':''}? Pastikan area alat aman.`))return;
    busy=true;buttons();set('#lc-message','Mengirim perintah…');
    try{const res=await request('command',body);set('#lc-message','Respons perangkat: '+res.message+'. '+(action==='gate'||action==='stop'?'Gerakan pintu mungkin masih berlangsung. ':'')+(action==='pump'?'Setelan AUTO; nilai PWM aktual mengikuti mode perangkat. ':'')+'Periksa kondisi fisik.');}
    catch(e){set('#lc-message','Perintah belum terkonfirmasi. '+(e.status===409||e.status===400?e.message:'Periksa perangkat; jangan ulangi otomatis. Gunakan STOP fisik bila diperlukan.'));if(e.status===403)disconnect('Sesi tidak aktif.');}
    finally{busy=false;device=null;readAt=0;await poll();buttons();}
  };
  const timer=setInterval(()=>{update();if(panel.classList.contains('active'))poll();},1500);
  nav.addEventListener('click',()=>{if(session)poll();});window.addEventListener('pagehide',()=>{clearInterval(timer);token='';},{once:true});
  if(initialTab==='local-control')navigate('local-control');
}
