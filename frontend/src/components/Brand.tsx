import { Link } from "react-router-dom";
import { LogoMark } from "./LogoMark";

export function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <LogoMark className="size-9 shrink-0 text-coffee sm:size-11" />
      <span className="whitespace-nowrap leading-tight">
        <span className="block text-[15px] font-extrabold tracking-wide text-ink sm:text-[19px]">小店导演</span>
        <span className="block text-[10px] text-secondary sm:text-[12.5px]">ShopFilm AI</span>
      </span>
    </Link>
  );
}
