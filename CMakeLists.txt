cmake_minimum_required(VERSION 3.15)
project(schedule_engine LANGUAGES CXX)

add_executable(schedule_engine main.cpp)
set_target_properties(schedule_engine PROPERTIES
  CXX_STANDARD 17
  CXX_STANDARD_REQUIRED YES
  CXX_EXTENSIONS NO
)
target_include_directories(schedule_engine SYSTEM PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/third_party")

if(WIN32)
  target_link_libraries(schedule_engine PRIVATE winhttp)
  if(MSVC)
    target_compile_options(schedule_engine PRIVATE /utf-8)
  endif()
else()
  find_package(PkgConfig QUIET)
  if(PKG_CONFIG_FOUND)
    pkg_check_modules(LIBCURL QUIET IMPORTED_TARGET libcurl)
  endif()
  if(TARGET PkgConfig::LIBCURL)
    target_link_libraries(schedule_engine PRIVATE PkgConfig::LIBCURL)
  else()
    find_package(CURL REQUIRED)
    target_link_libraries(schedule_engine PRIVATE CURL::libcurl)
  endif()
endif()

# Хранилище подписок бота: SQLite через C API.
find_package(SQLite3 REQUIRED)
add_executable(chat_store chat_store.cpp)
set_target_properties(chat_store PROPERTIES
  CXX_STANDARD 17
  CXX_STANDARD_REQUIRED YES
  CXX_EXTENSIONS NO
)
target_link_libraries(chat_store PRIVATE SQLite::SQLite3)
if(MSVC)
  target_compile_options(chat_store PRIVATE /utf-8)
endif()
