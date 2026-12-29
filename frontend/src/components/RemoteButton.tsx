import {useLayoutEffect,useRef,useState} from 'react'
import {motion} from 'framer-motion'

interface IconButtonProps {
  label: string
  children: React.ReactNode
  className?: string
  disabled?: boolean
  onClick?: (meta?: { repeat?: boolean }) => Promise<any> | any
  repeat?: boolean
  feedbackState?: 'ok' | 'fail' | null
}

export default function IconButton({
  label,
  children,
  className = '',
  disabled,
  onClick,
  repeat = false,
  feedbackState = null,
}: IconButtonProps) {
  const timer = useRef<number | undefined>(undefined)
  const flash = useRef<number | undefined>(undefined)
  const sequence = useRef(0)
  const action = useRef(onClick)
  const [feedback, setFeedback] = useState<'ok' | 'fail' | null>(null)
  const [holding, setHolding] = useState(false)
  useLayoutEffect(()=>{action.current=onClick},[onClick])

  function stopRepeat(){
    sequence.current++
    clearTimeout(timer.current)
    setHolding(false)
  }
  useLayoutEffect(()=>{
    stopRepeat()
    window.addEventListener('blur',stopRepeat)
    document.addEventListener('visibilitychange',stopRepeat)
    return ()=>{
      sequence.current++
      clearTimeout(timer.current)
      clearTimeout(flash.current)
      window.removeEventListener('blur',stopRepeat)
      document.removeEventListener('visibilitychange',stopRepeat)
    }
  },[disabled])

  async function press(id:number, count:number){
    if(id!==sequence.current||document.hidden||disabled)return
    const start=performance.now()
    const ok=await action.current?.({repeat:count>0})!==false
    if(id!==sequence.current)return
    if(!repeat||!ok){
      clearTimeout(flash.current)
      setFeedback(ok?'ok':'fail')
      flash.current=window.setTimeout(()=>setFeedback(null),180)
      stopRepeat()
      return
    }
    const delay=count<4?320:count<10?220:count<20?150:95
    const speed=Math.max(.75,Math.min(1.5,Number(localStorage.repeatSpeed)||1))
    timer.current=window.setTimeout(()=>void press(id,count+1),Math.max(32,delay*speed-(performance.now()-start)))
  }

  function startRepeat(e:React.PointerEvent<HTMLButtonElement>){
    if(disabled||document.hidden||!e.isPrimary||e.button!==0)return
    e.preventDefault()
    stopRepeat()
    e.currentTarget.setPointerCapture?.(e.pointerId)
    setHolding(true)
    void press(sequence.current,0)
  }

  function handleClick(e:React.MouseEvent<HTMLButtonElement>){
    if(repeat&&e.detail!==0)return
    if(repeat)void action.current?.()
    else void press(++sequence.current,0)
  }

  return (
    <motion.button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={handleClick}
      onPointerDown={repeat ? startRepeat : undefined}
      onPointerUp={repeat ? stopRepeat : undefined}
      onPointerLeave={repeat ? stopRepeat : undefined}
      onPointerCancel={repeat ? stopRepeat : undefined}
      onLostPointerCapture={repeat ? stopRepeat : undefined}
      className={`flex items-center justify-center border border-denon-border/70 bg-denon-surface/70 text-denon-text transition-[background-color,filter,box-shadow] hover:brightness-110 active:brightness-90 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:brightness-100 ${
        holding || (feedbackState || feedback) === 'ok'
          ? 'ring-2 ring-denon-green/70 bg-denon-green/15'
          : (feedbackState || feedback) === 'fail'
            ? 'ring-2 ring-denon-red/80 bg-denon-red/15'
            : ''
      } ${className}`}
    >
      {children}
    </motion.button>
  )
}
