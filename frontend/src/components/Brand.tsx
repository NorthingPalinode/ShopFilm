import { Clapperboard } from "lucide-react";
import { Link } from "react-router-dom";

export function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <span className="flex size-9 items-center justify-center rounded-xl bg-brew text-oat">
        <Clapperboard className="size-5" />
      </span>
      <span className="flex items-baseline gap-1.5">
        <span className="text-[17px] font-bold tracking-tight text-brew">小店导演</span>
        <span className="text-[13px] font-semibold italic text-caramel">ShopFilm AI</span>
      </span>
    </Link>
  );
}
