import {t} from './locale'
import ReactDOM from 'react-dom/client'
import App from './App'
import { DEMO_MODE } from './demoData'
import './index.css'

const root=ReactDOM.createRoot(document.getElementById('root')!)
async function boot(){
  if(!DEMO_MODE){
    try{
      const info=await fetch('/api/v1/session',{cache:'no-store'})
      if(info.ok && !(await info.json()).role){
        root.render(<form className="card toolbox mx-auto mt-12 max-w-md" onSubmit={async e=>{
          e.preventDefault()
          const token=new FormData(e.currentTarget).get('token')
          const result=await fetch('/api/v1/session',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})})
          if(result.ok)location.reload()
          else alert('Unable to sign in')
        }}><h1>{t("Dashboard sign in")}</h1><input required name="token" autoComplete="current-password" type="password" placeholder={t("Access token")}/><button>{t("Sign in")}</button></form>)
        return
      }
    }catch{root.render(<button className="btn-primary" onClick={()=>location.reload()}>{t("Offline · Retry")}</button>);return}
  }
  root.render(<App/>)
}
void boot()
if('serviceWorker' in navigator && location.protocol==='https:') void navigator.serviceWorker.register('/sw.js')
