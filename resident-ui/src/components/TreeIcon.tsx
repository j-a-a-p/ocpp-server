import Icon from "@ant-design/icons";
import type { CSSProperties, SVGProps } from "react";

// Ant Design has no tree icon. This one is drawn like its outlined icons: an outline in the current color.
const TreeSvg = (props: SVGProps<SVGSVGElement>) => (
  <svg
    {...props}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.9"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M12 2.5 6 10.5h3.2L4.5 17h15L14.8 10.5H18z" />
    <path d="M12 17v4.5" />
  </svg>
);

const TreeIcon: React.FC<{ style?: CSSProperties; className?: string }> = (props) => <Icon component={TreeSvg} {...props} />;

export default TreeIcon;
