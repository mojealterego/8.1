//! Single-owner safe interface over the native fabric. No Send/Sync contract.
use std::{ffi::c_void, marker::PhantomData, ptr::NonNull, rc::Rc};

#[repr(C)]
#[derive(Debug, PartialEq, Eq)]
pub struct Frame { pub status: i32, pub work: u32, pub macs: u32, pub outputs: [i32; 36] }
#[derive(Debug, PartialEq, Eq)]
pub enum Error { Invalid, Busy, Pressure, System, NativeContract }
fn check(code: i32) -> Result<(), Error> {
    match code { 0=>Ok(()), 1=>Err(Error::Invalid), 2=>Err(Error::Busy), 3=>Err(Error::Pressure), 4=>Err(Error::System), _=>Err(Error::NativeContract) }
}
extern "C" {
    fn ocr_fabric_create() -> *mut c_void;
    fn ocr_fabric_destroy(f: *mut c_void);
    fn ocr_fabric_acquire(f: *mut c_void,lane:u32,token:*mut u64,input:*mut *mut i32)->i32;
    fn ocr_fabric_submit(f:*mut c_void,lane:u32,token:u64,limit:u32,budget_ns:u64)->i32;
    fn ocr_fabric_run(f:*mut c_void,available_bytes:u64,workers:u32)->i32;
    fn ocr_fabric_result(f:*mut c_void,lane:u32,token:u64,result:*mut *const Frame)->i32;
    fn ocr_fabric_release(f:*mut c_void,lane:u32,token:u64)->i32;
}
pub struct Fabric { raw: NonNull<c_void>, _owner: PhantomData<Rc<()>> }
impl Fabric {
    pub fn new() -> Result<Self,Error> {
        let raw=NonNull::new(unsafe { ocr_fabric_create() }).ok_or(Error::System)?;
        Ok(Self { raw, _owner: PhantomData })
    }
    pub fn submit(&mut self,lane:u32,input:[i32;16],limit:u32,budget_ns:u64)->Result<u64,Error> {
        let mut token=0; let mut ptr=std::ptr::null_mut();
        unsafe {
            check(ocr_fabric_acquire(self.raw.as_ptr(),lane,&mut token,&mut ptr))?;
            if ptr.is_null() || token==0 {
                let _=ocr_fabric_release(self.raw.as_ptr(),lane,token);
                return Err(Error::NativeContract);
            }
            std::ptr::copy_nonoverlapping(input.as_ptr(),ptr,16);
            if let Err(e)=check(ocr_fabric_submit(self.raw.as_ptr(),lane,token,limit,budget_ns)) {
                check(ocr_fabric_release(self.raw.as_ptr(),lane,token))?;
                return Err(e);
            }
        }
        Ok(token)
    }
    pub fn run(&mut self,available_bytes:u64,workers:u32)->Result<(),Error> {
        check(unsafe { ocr_fabric_run(self.raw.as_ptr(),available_bytes,workers) })
    }
    pub fn result(&self,lane:u32,token:u64)->Result<&Frame,Error> {
        let mut ptr=std::ptr::null();
        check(unsafe { ocr_fabric_result(self.raw.as_ptr(),lane,token,&mut ptr) })?;
        // The result is immutable until the next mutable operation; its lifetime
        // is tied to self and Drop cannot run while the borrow is live.
        unsafe { ptr.as_ref() }.ok_or(Error::NativeContract)
    }
    pub fn release(&mut self,lane:u32,token:u64)->Result<(),Error> {
        check(unsafe { ocr_fabric_release(self.raw.as_ptr(),lane,token) })
    }
}
impl Drop for Fabric { fn drop(&mut self) { unsafe { ocr_fabric_destroy(self.raw.as_ptr()) } } }

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_roundtrip() {
        let mut f=Fabric::new().unwrap();
        let id=f.submit(0,[0;16],8192,1_000_000_000).unwrap();
        assert_eq!(f.run(159*1024*1024,1),Err(Error::Pressure));
        f.run(160*1024*1024,1).unwrap();
        assert_eq!(f.result(0,id).unwrap().outputs,[0;36]);
        assert_eq!(f.result(0,id).unwrap().status,0);
        f.release(0,id).unwrap();
        assert_eq!(f.result(0,id),Err(Error::Invalid));
    }
}
