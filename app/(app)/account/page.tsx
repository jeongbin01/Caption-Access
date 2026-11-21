import type { Metadata } from "next"
import { AccountView } from "@/components/account/account-view"

export const metadata: Metadata = {
  title: "계정과 결제",
  description: "계정, 요금제, 이 브라우저의 데이터를 관리하세요.",
}

export default function AccountPage() {
  return <AccountView />
}
