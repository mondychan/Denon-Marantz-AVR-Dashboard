import {expect,test} from 'vitest'
import {parseKeys} from './CustomKeys'

test('quick keys preserve order and exclude unrecognized or destructive controls',()=>{
  expect(parseKeys('["SEARCH","POWER","HOME","SEARCH","1",123]')).toEqual(['SEARCH','HOME','1'])
  expect(parseKeys('{')).toEqual([])
  expect(parseKeys(null)).toEqual([])
})
