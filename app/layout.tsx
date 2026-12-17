import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";
export const metadata = { title: "FleetOS | Fleet overview" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
