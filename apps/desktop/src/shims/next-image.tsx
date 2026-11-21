import React from "react";

export type ImageProps = Omit<React.ImgHTMLAttributes<HTMLImageElement>, "src"> & {
  src: string | { src: string };
  alt: string;
  width?: number | string;
  height?: number | string;
  priority?: boolean;
  unoptimized?: boolean;
};

export default function Image({
  src,
  alt,
  width,
  height,
  className,
  priority,
  unoptimized,
  ...rest
}: ImageProps) {
  const resolvedSrc = typeof src === "string" ? src : src?.src || "";
  return (
    <img
      src={resolvedSrc}
      alt={alt || ""}
      width={width}
      height={height}
      className={className}
      loading={priority ? "eager" : "lazy"}
      {...rest}
    />
  );
}
