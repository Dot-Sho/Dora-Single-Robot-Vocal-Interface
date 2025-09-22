mod ffi {
    use serde::{Serialize, Deserialize};
    #[derive(Debug, Default, Clone, PartialEq, Eq, Serialize, Deserialize)]
    pub struct U16String {
        pub chars: Vec<u16>,
    }
}
impl crate::_core::InternalDefault for ffi::U16String {
    fn _default() -> Self {
        Default::default()
    }
}
impl ffi::U16String {
    #[allow(dead_code)]
    fn from_str(arg: &str) -> Self {
        Self {
            chars: crate::_core::widestring::U16String::from_str(arg).into_vec(),
        }
    }
}
