export default process.env.STATIC_BUILD
  ? { output: "export", devIndicators: false }
  : {
      devIndicators: false,
      async rewrites() {
        return [
          {
            source: "/api/:path*",
            destination: "http://127.0.0.1:8000/:path*",
          },
        ];
      },
    };
