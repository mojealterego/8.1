use std::{env, fs, path::PathBuf, process::Command};
fn run(cmd: &mut Command) {
    assert!(cmd.status().expect("native tool unavailable").success(), "native tool failed: {cmd:?}");
}
fn main() {
    let target = env::var("TARGET").unwrap();
    let host = env::var("HOST").unwrap();
    let os = env::var("CARGO_CFG_TARGET_OS").unwrap();
    assert!(os == "linux" || os == "android", "Linux/Android only");
    let src = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap()).join("../src");
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    for file in ["snn.c", "snn.h", "r3mem.h", "fabric.c", "fabric.h", "priority.h", "checkpoint.inc", "generate_weights.py"] {
        println!("cargo:rerun-if-changed={}", src.join(file).display());
    }
    let tool = |key: &str, default: &str| {
        let specific = format!("{key}_{}", target.replace('-', "_"));
        println!("cargo:rerun-if-env-changed={specific}");
        println!("cargo:rerun-if-env-changed={key}");
        env::var_os(&specific).or_else(|| if target == host { env::var_os(key).or_else(|| Some(default.into())) } else { None })
            .unwrap_or_else(|| panic!("cross build requires {specific}"))
    };
    println!("cargo:rerun-if-env-changed=PYTHON");
    run(Command::new(env::var_os("PYTHON").unwrap_or_else(|| "python3".into()))
        .args(["-I", "-c", "import runpy,sys,pathlib; pathlib.Path(sys.argv[2]).write_text(runpy.run_path(sys.argv[1])['generate'](),encoding='ascii')"])
        .arg(src.join("generate_weights.py")).arg(out.join("weights.inc")));
    fs::copy(src.join("snn.c"), out.join("snn.c")).expect("copy SNN source");
    let cc = tool("CC", "cc"); let ar = tool("AR", "ar");
    for (name, source) in [("snn", out.join("snn.c")), ("fabric", src.join("fabric.c"))] {
        run(Command::new(&cc).args(["-std=c11", "-O2", "-fPIC", "-Wall", "-Wextra", "-Werror", "-pthread", "-I"])
            .arg(&src).arg("-c").arg(source).arg("-o").arg(out.join(format!("{name}.o"))));
    }
    let archive = out.join("libocr_fabric.a");
    match fs::remove_file(&archive) { Ok(()) => (), Err(e) if e.kind()==std::io::ErrorKind::NotFound => (), Err(e)=>panic!("remove archive: {e}") }
    run(Command::new(ar).arg("crs").arg(archive).arg(out.join("snn.o")).arg(out.join("fabric.o")));
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=ocr_fabric");
    if os == "linux" { println!("cargo:rustc-link-lib=pthread"); }
}
