import Link from "next/link";

export default function NotFound() {
  return <div className="py-16 text-center"><h1 className="mb-2 text-[22px] font-semibold">Page not found</h1><p className="mb-4 text-mute">The address may be wrong, or the page may have moved.</p><Link className="text-[#1757ac] underline" href="/">Go to the dashboard</Link></div>;
}
