// Public, read-only monitoring. No login, user credentials, API writes or device commands.
// Firebase Rules must allow unauthenticated reads ONLY on approved monitoring nodes.
import {config} from './config.js?v=2.1';
import {firebaseWebConfig} from './firebase-config.js?v=2.1';
import {reading,prediction,records,log} from './data-model.js?v=2.1';

export function createFirebaseSource(){
  let cb, active=false, generation=0, unsubs=[];
  const blank=()=>({latest:null,history:[],prediction:null,predictionHistory:[],connected:null,health:null,logs:[],backend:null,errors:{},reads:{}});
  let state=blank();
  const emit=()=>{if(active)cb?.onData({...state,errors:{...state.errors},reads:{...state.reads}});};
  const error=(key,e)=>{state.errors[key]=e?.code||e?.message||String(e);emit();};
  const mark=key=>{delete state.errors[key];state.reads[key]=Date.now();};
  const cleanup=()=>{generation++;for(const off of unsubs.splice(0))off();};
  const path=k=>String(config.paths?.[k]||'').replaceAll('{deviceId}',config.deviceId);
  const mapRead=v=>{const r=reading(v,config);return r?.source&&/demo|simul|mock|example/i.test(r.source)?null:r;};
  const mapPred=v=>prediction(v,config);
  const mapLog=v=>log(v,config);

  async function start(next){
    cleanup();cb=next;active=true;state=blank();emit();const g=generation;
    // The public dashboard uses direct database reads, not authenticated REST endpoints.
    if(config.transport!=='firebase'){error('config',new Error('Public monitoring requires Firebase transport.'));return;}
    if(!['apiKey','authDomain','databaseURL','projectId','appId'].every(k=>typeof firebaseWebConfig[k]==='string'&&firebaseWebConfig[k].trim())){error('config',new Error('Web configuration incomplete.'));return;}
    try{
      const [a,d]=await Promise.all([import('https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js'),import('https://www.gstatic.com/firebasejs/10.14.1/firebase-database.js')]);
      if(!active||g!==generation)return;
      // A named app isolates this public view from any previously cached operator session.
      const name='aquaflow-public';
      const app=a.getApps().find(x=>x.name===name)||a.initializeApp(firebaseWebConfig,name);
      const database=d.getDatabase(app);
      const subscribe=(key,ref,convert,fallback)=>{
        unsubs.push(d.onValue(ref,s=>{
          if(!active||g!==generation)return;
          try{state[key]=convert(s.val());mark(key);emit();}
          catch(e){state[key]=fallback;error(key,e);}
        },e=>{if(active&&g===generation){state[key]=fallback;error(key,e);}}));
      };
      subscribe('connected',d.ref(database,'.info/connected'),v=>v===true,false);
      for(const [key,fn,many] of [['latest',mapRead,false],['history',mapRead,true],['prediction',mapPred,false],['predictionHistory',mapPred,true],['logs',mapLog,true]]){
        const p=path(key);if(!p)continue;
        let ref=d.ref(database,p);
        if(many){const limit=Math.min(1000,Math.max(1,config.historyLimit||100));ref=d.query(ref,d.orderByKey(),d.limitToLast(limit));}
        subscribe(key,ref,many?v=>records(v,fn):fn,many?[]:null);
      }
    }catch(e){if(active&&g===generation)error('config',e);}
  }
  return {start,stop(){active=false;cleanup();cb=null;}};
}
