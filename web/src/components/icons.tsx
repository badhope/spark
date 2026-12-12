import { useId } from "react"
import {
  Archive,
  ArrowUp,
  Bell,
  Brain,
  Bug,
  Check,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock,
  Command,
  Copy,
  Download,
  Ellipsis,
  ExternalLink,
  File,
  FileDiff,
  Folder,
  GitFork,
  Globe,
  History,
  Home,
  Image,
  Info,
  KeyRound,
  Layers,
  Menu,
  MessageCircle,
  Mic,
  Monitor,
  Moon,
  Paperclip,
  Pencil,
  Pin,
  Plus,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Smartphone,
  Square,
  SquareTerminal,
  Stethoscope,
  Sun,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Wrench,
  X,
  type LucideIcon,
  type LucideProps,
} from "lucide-react"

type P = Omit<LucideProps, "size"> & { size?: number }

/** 统一图标尺寸/线宽；具体路径交给 lucide，不再手绘 40 多个 SVG。 */
function icon(Glyph: LucideIcon) {
  return function Icon({ size = 16, strokeWidth = 1.8, ...rest }: P) {
    return <Glyph {...rest} size={size} strokeWidth={strokeWidth} aria-hidden="true" />
  }
}

export const IconPlus = icon(Plus)
export const IconHome = icon(Home)
export const IconChat = icon(MessageCircle)
export const IconMic = icon(Mic)
export const IconPencil = icon(Pencil)
export const IconMore = icon(Ellipsis)
export const IconShield = icon(ShieldCheck)
export const IconArchive = icon(Archive)
export const IconRefresh = icon(RefreshCw)
export const IconFork = icon(GitFork)
export const IconStethoscope = icon(Stethoscope)
export const IconWrench = icon(Wrench)
export const IconSend = icon(ArrowUp)
export const IconStop = icon(Square)
export const IconCopy = icon(Copy)
export const IconCheck = icon(Check)
export const IconThumbUp = icon(ThumbsUp)
export const IconThumbDown = icon(ThumbsDown)
export const IconDownload = icon(Download)
export const IconChevronRight = icon(ChevronRight)
export const IconChevronDown = icon(ChevronDown)
export const IconX = icon(X)
export const IconSettings = icon(Settings)
export const IconSearch = icon(Search)
export const IconFileDiff = icon(FileDiff)
export const IconTrash = icon(Trash2)
export const IconClock = icon(Clock)
export const IconHistory = icon(History)
export const IconImage = icon(Image)
export const IconFile = icon(File)
export const IconCommand = icon(Command)
export const IconSun = icon(Sun)
export const IconMoon = icon(Moon)
export const IconMonitor = icon(Monitor)
export const IconMenu = icon(Menu)
export const IconPaperclip = icon(Paperclip)
export const IconExternal = icon(ExternalLink)
export const IconFolder = icon(Folder)
export const IconLayers = icon(Layers)
export const IconKey = icon(KeyRound)
export const IconGlobe = icon(Globe)
export const IconSmartphone = icon(Smartphone)
export const IconBell = icon(Bell)
export const IconTerminal = icon(SquareTerminal)
export const IconInfo = icon(Info)
export const IconHelp = icon(CircleHelp)
export const IconBrain = icon(Brain)
export const IconBug = icon(Bug)
export const IconPin = icon(Pin)

/** Spark 品牌星芒使用双色渐变，保留自有绘制；其余图标统一走 lucide。 */
export const IconSpark = ({ size = 20, ...p }: P) => {
  const gradId = `spark-grad-${useId().replace(/:/g, "")}`
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true" {...p}>
      <path
        d="M12 2c.7 3.9 2.4 6.1 6.2 7.3-.7 1.1-1.3 2-1.7 3.5M12 2C9.6 5.4 7.6 7.3 3.9 8.2c.8 1.4 1.6 2.4 2.5 3.6M12 2c1.2 4.9 3.4 7.9 7.9 9.4M12 22c-.6-3.4-2.1-5.3-5.4-6.4.6-1 1.1-1.7 1.5-3M12 22c2-3 3.7-4.6 7-5.5-.7-1.2-1.4-2-2.2-3M12 22c-1-4.2-2.9-6.8-6.8-8.1"
        stroke={`url(#${gradId})`}
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <defs>
        <linearGradient id={gradId} x1="4" y1="2" x2="20" y2="22" gradientUnits="userSpaceOnUse">
          <stop stopColor="var(--accent-strong)" />
          <stop offset="1" stopColor="var(--accent)" />
        </linearGradient>
      </defs>
    </svg>
  )
}
