import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const AUTH_PAGES = ["/login", "/register"];
// Every page that renders account data. Client-side checks still run; this avoids flashing
// private layouts to signed-out visitors and keeps deep links consistent.
const PROTECTED_PAGES = [
  "/dashboard",
  "/stock",
  "/watchlist",
  "/research",
  "/settings",
  "/track-record",
];

const matches = (pathname: string, prefixes: string[]) =>
  prefixes.some((p) => pathname === p || pathname.startsWith(p + "/"));

export function proxy(request: NextRequest) {
  const token = request.cookies.get("access_token")?.value;
  const refresh = request.cookies.get("refresh_token")?.value;
  const { pathname } = request.nextUrl;

  if (matches(pathname, AUTH_PAGES) && token) {
    return NextResponse.redirect(new URL("/dashboard", request.url));
  }
  // A refresh token alone can still restore the session client-side.
  if (matches(pathname, PROTECTED_PAGES) && !token && !refresh) {
    const login = new URL("/login", request.url);
    login.searchParams.set("next", pathname + request.nextUrl.search);
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico).*)"],
};
